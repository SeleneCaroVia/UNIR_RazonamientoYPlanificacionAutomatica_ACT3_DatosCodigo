#!/usr/bin/env python3
"""Ejecuta cada planificador 10 veces por instancia y guarda todo en un CSV.
Uso (terminal Linux/WSL, desde la carpeta del proyecto): python3 experimentos.py
Requiere: LPG-td, COLIN y Validate (VAL).
Cada lanzamiento crea una carpeta resultados_<fecha>/ con el CSV, los logs, los planes
y las salidas de VAL.
"""
import csv, os, re, resource, shutil, signal, subprocess, tempfile, time
from datetime import datetime
from pathlib import Path

# ---------------- CONFIGURACIÓN (revisa estas rutas y límites) ----------------
BASE = Path(__file__).resolve().parent
LPG = "/home/selene/planners/up-lpg/up_lpg/lpg"
COLIN = "/mnt/c/Users/selen/Documents/UNIR/UNIR_MasterIA_Actividades/UNIR_RazonamientoYPlanificacionAutomatica_ACT3/Planificadors/npg-master/release/colin/colin-clp"
VAL = "/home/selene/.vscode-server/data/User/globalStorage/jan-dolejsi.pddl/val/Val-20210401.1-Linux/bin/Validate"

CARPETA_PDDL = BASE / "PDDL"
INSTANCIAS = [1, 8, 13, 17, 20]
EJECUCIONES = 10
LIMITE_TIEMPO_S = 300
LIMITE_MEMORIA_MB = 4096
TOLERANCIA_VAL = "0.001"
# -----------------------------------------------------------------------------

COMANDOS = {
    "LPG-td": lambda semilla: [LPG, "-o", "domain.pddl", "-f", "problem.pddl",
                               "-n", "1", "-seed", str(semilla),
                               "-cputime", str(LIMITE_TIEMPO_S)],
    "COLIN": lambda semilla: [COLIN, "domain.pddl", "problem.pddl"],
}

CAMPOS = ["planificador", "instancia", "ejecucion", "semilla",
          # qué ha hecho el planificador
          "estado_planificador", "plan_encontrado", "tiempo_s", "memoria_mb", "codigo_salida",
          # datos del plan (si lo hay, aunque sea inválido)
          "makespan", "longitud",
          # qué dice VAL
          "val_resultado", "val_motivo", "val_detalle", "valor_metrica", "data_stored",
          # resumen
          "resuelto"]

ACCION = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*:\s*(\([^)]*\))\s*\[(\d+(?:\.\d+)?)\]")


def ultimo_plan(texto):
    """Devuelve el último bloque de líneas 'inicio: (acción) [duración]'."""
    bloques, actual = [], []
    for linea in texto.splitlines():
        m = ACCION.match(linea)
        if m:
            actual.append((float(m[1]), m[2], float(m[3])))
        elif actual:
            bloques.append(actual)
            actual = []
    if actual:
        bloques.append(actual)
    return bloques[-1] if bloques else []


def limitar_memoria():
    limite = LIMITE_MEMORIA_MB * 1024 * 1024
    resource.setrlimit(resource.RLIMIT_AS, (limite, limite))


def validar(carpeta, plan, fichero_salida):
    """Valida el plan con VAL y devuelve las columnas val_*, valor_metrica y data_stored."""
    fichero = carpeta / "plan_val.txt"
    fichero.write_text("".join(f"{t:.4f}: {a} [{d:.4f}]\n" for t, a, d in plan))
    try:
        r = subprocess.run([VAL, "-v", "-t", TOLERANCIA_VAL, "domain.pddl", "problem.pddl",
                            fichero.name], cwd=carpeta, capture_output=True, text=True,
                           errors="replace", timeout=120)
    except subprocess.TimeoutExpired:
        return {"val_resultado": "no_validado", "val_motivo": "timeout_de_val"}
    texto = r.stdout + r.stderr
    fichero_salida.write_text(texto)

    if "Plan valid" in texto:
        valor = re.search(r"Final value:\s*([-+\d.eE]+)", texto)
        cambios = re.findall(r"Updating \(data-stored\) \(([-+\d.eE]+)\) by ([-+\d.eE]+) increase", texto)
        return {"val_resultado": "valido",
                "valor_metrica": float(valor[1]) if valor else "",
                "data_stored": float(cambios[-1][0]) + float(cambios[-1][1]) if cambios else ""}

    motivos = [("unsatisfied precondition", "precondicion_no_satisfecha"),
               ("unsatisfied invariant", "invariante_no_satisfecho"),
               ("mutex", "acciones_mutex"),
               ("Goal not satisfied", "objetivo_no_alcanzado"),
               ("Bad plan", "plan_mal_formado"),
               ("Problem in", "error_de_lectura")]
    motivo = next((m for clave, m in motivos if clave.lower() in texto.lower()), "otro")
    if "Plan Repair Advice:" in texto:
        detalle = texto.split("Plan Repair Advice:")[1].split("Failed plans:")[0]
    else:
        detalle = "\n".join(texto.strip().splitlines()[-5:])
    return {"val_resultado": "invalido", "val_motivo": motivo,
            "val_detalle": " ".join(detalle.split())[:500]}


def ejecutar(planificador, instancia, semilla, planes, nombre):
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        shutil.copy(CARPETA_PDDL / "domain.pddl", tmp / "domain.pddl")
        shutil.copy(CARPETA_PDDL / f"instance-{instancia}.pddl", tmp / "problem.pddl")
        previos = {p.name for p in tmp.iterdir()} | {"salida.txt"}

        agotado = False
        with open(tmp / "salida.txt", "w") as salida:
            inicio = time.perf_counter()
            proceso = subprocess.Popen(COMANDOS[planificador](semilla), cwd=tmp, stdout=salida,
                                       stderr=subprocess.STDOUT, preexec_fn=limitar_memoria,
                                       start_new_session=True)
            # wait4 da la memoria máxima usada, también cuando se agota el tiempo
            pid = 0
            try:
                while pid == 0:
                    pid, status, uso = os.wait4(proceso.pid, os.WNOHANG)
                    if pid == 0:
                        if time.perf_counter() - inicio > LIMITE_TIEMPO_S:
                            agotado = True
                            os.killpg(proceso.pid, signal.SIGKILL)
                            pid, status, uso = os.wait4(proceso.pid, 0)
                        else:
                            time.sleep(0.01)
            finally:
                if pid == 0:  # Ctrl+C
                    os.killpg(proceso.pid, signal.SIGKILL)
            duracion = time.perf_counter() - inicio
            codigo = os.waitstatus_to_exitcode(status)
            proceso.returncode = codigo

        log = (tmp / "salida.txt").read_text(errors="replace")

        # Primero el fichero de plan (LPG-td lo genera); si no hay, la salida por pantalla
        plan = []
        for f in sorted(tmp.iterdir()):
            if f.name not in previos:
                plan = ultimo_plan(f.read_text(errors="replace")) or plan
        plan = plan or ultimo_plan(log)

        if agotado:
            estado = "tiempo"
        elif codigo != 0:
            sin_memoria = re.search(r"bad_alloc|out of memory|not enough memory|cannot allocate",
                                    log, re.IGNORECASE)
            estado = "memoria" if sin_memoria else "error"
        else:
            estado = "plan_encontrado" if plan else "sin_solucion"

        fila = {"estado_planificador": estado, "plan_encontrado": int(bool(plan)),
                "tiempo_s": round(duracion, 3), "memoria_mb": round(uso.ru_maxrss / 1024, 2),
                "codigo_salida": codigo, "val_resultado": "no_validado",
                "val_motivo": "no_hay_plan"}
        if plan:
            (planes / f"{nombre}.plan").write_text(
                "".join(f"{t:.4f}: {a} [{d:.4f}]\n" for t, a, d in plan))
            fila.update(makespan=round(max(t + d for t, _, d in plan), 4),
                        longitud=len(plan), val_motivo="")
            fila.update(validar(tmp, plan, planes / f"{nombre}.val.txt"))
        fila["resuelto"] = int(estado == "plan_encontrado" and fila["val_resultado"] == "valido")
        return fila, log


def main():
    faltan = [r for r in (LPG, COLIN, VAL) if not os.access(r, os.X_OK)]
    faltan += [str(p) for p in [CARPETA_PDDL / "domain.pddl"] +
               [CARPETA_PDDL / f"instance-{i}.pddl" for i in INSTANCIAS] if not p.is_file()]
    if faltan:
        raise SystemExit("No se encuentra o no es ejecutable:\n  " + "\n  ".join(faltan))

    salida = BASE / f"resultados_{datetime.now():%Y%m%d_%H%M%S}"
    logs, planes = salida / "logs", salida / "planes"
    logs.mkdir(parents=True)
    planes.mkdir()
    with open(salida / "resultados.csv", "w", newline="", encoding="utf-8") as f:
        escritor = csv.DictWriter(f, fieldnames=CAMPOS)
        escritor.writeheader()
        for planificador in COMANDOS:
            for instancia in INSTANCIAS:
                for n in range(1, EJECUCIONES + 1):
                    nombre = f"{planificador}_i{instancia}_r{n}"
                    fila, log = ejecutar(planificador, instancia, n, planes, nombre)
                    fila.update(planificador=planificador, instancia=instancia, ejecucion=n,
                                semilla=n if planificador == "LPG-td" else "")
                    escritor.writerow(fila)
                    f.flush()  # si se interrumpe, lo ya hecho queda guardado
                    (logs / f"{nombre}.log").write_text(log)
                    print(f"{nombre}: {fila['estado_planificador']} | VAL: {fila['val_resultado']} "
                          f"{fila.get('val_motivo', '')}", flush=True)


if __name__ == "__main__":
    main()