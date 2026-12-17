# Reabastecimiento intrahospitalario de oxígeno medicinal con prioridad clínica

Simulación Monte Carlo, optimización entera mixta (MILP) y decisión multicriterio para planificar el reabastecimiento de oxígeno de un hospital con red sectorizada: qué fuentes habilitar, cuándo rellenar cada estanque y cómo repartir el gas entre la UPC, los pabellones y la hospitalización general.

Proyecto final del curso Investigación de Operaciones, Doctorado en Ingeniería (consorcio Universidad de Valparaíso – Universidad de Tarapacá).
Autores: Sebastián Ibarra Vera y Eyleen Spencer Yates.

## Estructura

```
data/                     Datos de entrada (independientes del código y de los resultados)
  parametros.yaml           cada parámetro con su valor y su origen (base, supuesto, calibrado o fuente)
  base_trimestral.csv       base determinística de consumo: 16 trimestres por área
src/oxigeno/              Código
  config.py                 lectura de los datos de entrada
  generador.py              base, generador Monte Carlo, calibración e instancias de diseño (P95)
  modelo.py                 MILP: variables, restricciones (1)-(10), criterios Z1-Z3, solver HiGHS
  multicriterio.py          AHP, procedimiento lexicográfico, frontera de Pareto, referente compensatorio
  simulacion.py             evaluación Monte Carlo (regla diaria de prioridad) y estadística
  verificacion.py           pruebas de verificación (Tabla 8) y validación del generador
  analisis.py               escenarios, evaluación, referente y sensibilidad
  graficos.py               figuras del informe
notebooks/
  Oxigeno_flujo_completo.ipynb   cuaderno central: llama a los módulos y ejecuta todo en una sola corrida
resultados/               Salidas de la corrida (CSV por tabla y resultados.json)
figuras/                  Figuras 1 y 2 del informe (PNG y PDF)
```

## Cómo ejecutar

```bash
python -m venv .venv && source .venv/bin/activate      # opcional
pip install -r requirements.txt
jupyter notebook notebooks/Oxigeno_flujo_completo.ipynb  # Kernel -> Restart & Run All
```

La corrida completa usa la semilla 2026 y tarda unos 5 minutos en un computador de escritorio. Regenera todo lo que está en `resultados/` y `figuras/`.

Para cambiar un supuesto (por ejemplo, la evaporación o la frecuencia de rellenos), edita `data/parametros.yaml` y vuelve a correr el cuaderno. Los módulos también se pueden usar sin el cuaderno:

```python
import sys; sys.path.insert(0, "src")
from oxigeno import config, generador as gen, analisis
P = config.cargar()
gen.preparar_base(P); gen.calibrar(P)
```

## Correspondencia con el informe

| Sección del informe | Dónde está |
|---|---|
| 3.1–3.4 Caso, datos y escenarios (Tablas 2–4) | `data/`, `generador.py` |
| 4 Formulación (Tabla 5, restricciones 1–10) | `modelo.py` |
| 5 Método multicriterio (Tablas 6–7) | `multicriterio.py` |
| 6 Verificación y validación (Tabla 8) | `verificacion.py` |
| 8.1 Planes y referente (Tablas 9–10) | `analisis.optimizar_escenarios`, `analisis.referente` |
| 8.2 Frontera de Pareto (Tabla 11) | `multicriterio.frontera`, `multicriterio.barrido` |
| 8.3 Evaluación Monte Carlo (Tabla 12) | `simulacion.py`, `analisis.evaluar` |
| 8.4 Sensibilidad (Tabla 13, Figura 2) | `analisis.suspension`, `variabilidad_y_4anios`, `sin_evaporacion` |

## Reproducibilidad

- Todos los generadores aleatorios parten de la semilla de `data/parametros.yaml`.
- El óptimo de cada instancia no depende de la versión de HiGHS; el tiempo de cómputo y el número de nodos sí. Para que los resultados no dependan de qué óptimo alternativo entregue el solver, el paso 3 desempata por inventario y la tabla de pagos del referente se construye en forma lexicográfica.
- Versiones usadas: Python 3.13, NumPy 2.5, pandas 3.0, SciPy 1.18 y Matplotlib 3.11.
