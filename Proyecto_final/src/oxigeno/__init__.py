"""Reabastecimiento intrahospitalario de oxígeno medicinal: generador Monte Carlo, MILP multicriterio y evaluación.

Módulos:
    config        lectura de data/parametros.yaml y data/base_trimestral.csv
    generador     base determinística, generador de demanda diaria, calibración e instancias de diseño
    modelo        MILP: variables, restricciones (1)-(10), criterios Z1-Z3 y solver HiGHS
    multicriterio AHP, procedimiento lexicográfico, frontera de Pareto y referente compensatorio
    simulacion    evaluación Monte Carlo con regla diaria de prioridad y estadística de comparación
    verificacion  verificación del modelo y validación del generador
    analisis      escenarios, evaluación, referente y sensibilidad
    graficos      figuras del informe
"""
from . import analisis, config, generador, graficos, modelo, multicriterio, simulacion, verificacion

__all__ = ["analisis", "config", "generador", "graficos", "modelo", "multicriterio", "simulacion", "verificacion"]
