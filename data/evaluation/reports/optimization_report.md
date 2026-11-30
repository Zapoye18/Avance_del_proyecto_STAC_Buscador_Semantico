# Reporte de optimización del buscador (EVA-03)

## Resumen

- Línea base: TF-IDF con coseno, n-gramas (1, 2), sin limpieza adicional.
- **Configuración seleccionada: stopwords + stemming + título x2.**
- nDCG@5: 0.808 → **0.895** (+0.087, IC 95 % [+0.030, +0.157]).
- MRR: 0.896 → **0.963**.
- Consultas con respuesta (40): mejoran 14, empeoran 1, sin cambio 25.
- Falsos positivos en consultas sin respuesta (6): 100% → 100%.

## Método

- Datos: 40 consultas con respuesta y 6 sin respuesta (EVA-01); 48 documentos.
- Métrica principal: **nDCG@5**, declarada antes de correr los experimentos. MRR como métrica secundaria.
- 160 configuraciones comparadas (64 TF-IDF y 96 BM25).
- Regla de selección: entre las configuraciones a menos de 0.005 de nDCG@5 del mejor resultado se elige la que cambia menos parámetros respecto a la línea base; el desempate es MRR.
- Cada configuración se compara con la línea base consulta por consulta con bootstrap pareado (5 000 remuestreos, semilla 0). Un intervalo que incluye 0 indica que la mejora podría ser ruido.

## Resultados de la configuración seleccionada

| Métrica | Línea base | Seleccionada | Δ |
|---|---|---|---|
| MRR | 0.896 | 0.963 | +0.067 |
| Precision@1 | 0.850 | 0.950 | +0.100 |
| Recall@1 | 0.479 | 0.523 | +0.044 |
| HitRate@1 | 0.850 | 0.950 | +0.100 |
| MAP@1 | 0.850 | 0.950 | +0.100 |
| nDCG@1 | 0.767 | 0.883 | +0.117 |
| Precision@3 | 0.483 | 0.558 | +0.075 |
| Recall@3 | 0.706 | 0.796 | +0.090 |
| HitRate@3 | 0.925 | 0.975 | +0.050 |
| MAP@3 | 0.687 | 0.800 | +0.113 |
| nDCG@3 | 0.766 | 0.876 | +0.109 |
| Precision@5 | 0.350 | 0.385 | +0.035 |
| Recall@5 | 0.815 | 0.877 | +0.062 |
| HitRate@5 | 0.975 | 0.975 | +0.000 |
| MAP@5 | 0.722 | 0.829 | +0.106 |
| nDCG@5 | 0.808 | 0.895 | +0.087 |
| Precision@10 | 0.195 | 0.202 | +0.007 |
| Recall@10 | 0.883 | 0.912 | +0.029 |
| HitRate@10 | 0.975 | 0.975 | +0.000 |
| MAP@10 | 0.749 | 0.840 | +0.091 |
| nDCG@10 | 0.835 | 0.907 | +0.072 |
| Falsos positivos (sin respuesta) | 100% | 100% | |

### Por categoría

| Categoría | Consultas | nDCG@5 base | nDCG@5 selec. | Δ | MRR base | MRR selec. |
|---|---|---|---|---|---|---|
| lenguaje natural | 20 | 0.902 | 0.960 | +0.058 | 0.963 | 1.000 |
| multi documento | 6 | 0.722 | 0.870 | +0.148 | 0.917 | 1.000 |
| palabra clave | 6 | 0.915 | 0.944 | +0.029 | 1.000 | 1.000 |
| paráfrasis/sinónimo | 8 | 0.558 | 0.717 | +0.159 | 0.635 | 0.812 |

### Consultas que cambian

| ID | Consulta | nDCG@5 base | nDCG@5 selec. | Δ |
|---|---|---|---|---|
| Q29 | ¿Cómo se autentican los jugadores y cuánto dura el token? | 0.119 | 1.000 | +0.881 |
| Q21 | ¿Qué riesgos pueden retrasar el lanzamiento de la actualización 1.4? | 0.248 | 1.000 | +0.752 |
| Q11 | ¿Cuánto tarda en cargar el juego en la consola anterior? | 0.356 | 0.826 | +0.470 |
| Q06 | volver a una versión anterior tras un error en producción | 0.521 | 0.945 | +0.424 |
| Q10 | el juego va lento cuando hay muchos enemigos en pantalla | 0.308 | 0.683 | +0.375 |
| Q38 | Coloso de Brasas | 0.754 | 0.926 | +0.172 |
| Q32 | ¿Cómo se despliega por etapas y con qué alertas se monitorea? | 0.847 | 1.000 | +0.153 |
| Q07 | ¿Qué criterios debe cumplir una versión para poder publicarse? | 0.726 | 0.879 | +0.153 |
| Q22 | ¿Cuándo es el lanzamiento y por qué no se despliega en viernes? | 0.708 | 0.821 | +0.114 |
| Q08 | ¿Cuál es el tiempo de respuesta de soporte para un jugador que perdió su progreso? | 0.920 | 1.000 | +0.080 |
| Q05 | ¿Qué pasó el 9 de octubre con las partidas guardadas? | 0.642 | 0.686 | +0.044 |
| Q18 | ¿Qué se acordó en la retrospectiva sobre documentar las decisiones de diseño? | 0.964 | 1.000 | +0.036 |
| Q20 | ¿Qué compensación recibieron los jugadores por el mantenimiento de noviembre? | 0.933 | 0.964 | +0.031 |
| Q15 | ¿Cuántos polígonos tiene la Guardiana del Faro y cuál es el límite? | 0.933 | 0.945 | +0.012 |
| Q30 | ¿Qué pruebas cubren la migración de formatos de guardado? | 0.612 | 0.398 | -0.214 |

## Experimentos de un solo factor

Cada fila cambia un parámetro respecto a la línea base.

| Configuración | MRR | nDCG@5 | Recall@5 | Δ nDCG@5 | IC 95 % | Mejora / empeora / igual |
|---|---|---|---|---|---|---|
| Línea base | 0.896 | 0.808 | 0.815 | +0.000 | [+0.000, +0.000] | 0 / 0 / 40 |
| N-gramas (1, 1) | 0.929 | 0.829 | 0.812 | +0.021 | [-0.019, +0.069] | 9 / 6 / 25 |
| N-gramas (1, 3) | 0.883 | 0.793 | 0.808 | -0.015 | [-0.043, +0.001] | 3 / 4 / 33 |
| Quitar stopwords | 0.963 | 0.877 | 0.842 | +0.069 | [+0.017, +0.132] | 13 / 3 / 24 |
| Stemming en español | 0.930 | 0.842 | 0.854 | +0.034 | [-0.011, +0.081] | 13 / 5 / 22 |
| TF sublineal | 0.942 | 0.837 | 0.827 | +0.029 | [+0.001, +0.065] | 9 / 3 / 28 |
| Título x2 | 0.912 | 0.824 | 0.838 | +0.016 | [+0.000, +0.038] | 7 / 1 / 32 |
| Título x3 | 0.901 | 0.815 | 0.827 | +0.007 | [-0.018, +0.036] | 8 / 6 / 26 |
| max_df 0.8 | 0.938 | 0.845 | 0.850 | +0.037 | [+0.004, +0.077] | 7 / 4 / 29 |
| max_df 0.5 | 0.938 | 0.849 | 0.850 | +0.041 | [+0.008, +0.080] | 9 / 3 / 28 |
| BM25 (k1=1.2, b=0.75) | 0.924 | 0.823 | 0.831 | +0.015 | [-0.023, +0.055] | 10 / 4 / 26 |

## Mejores combinaciones

### Top 10 por nDCG@5 (toda la cuadrícula)

| Configuración | MRR | nDCG@5 | Recall@5 | Δ nDCG@5 | IC 95 % | Mejora / empeora / igual |
|---|---|---|---|---|---|---|
| stopwords + stemming + título x2 + max_df 0.5 | 0.963 | 0.896 | 0.877 | +0.088 | [+0.030, +0.158] | 14 / 1 / 25 |
| stopwords + stemming + título x2 | 0.963 | 0.895 | 0.877 | +0.087 | [+0.030, +0.157] | 14 / 1 / 25 |
| stopwords + stemming | 0.963 | 0.886 | 0.877 | +0.078 | [+0.023, +0.144] | 15 / 2 / 23 |
| stopwords + stemming + max_df 0.5 | 0.963 | 0.885 | 0.877 | +0.077 | [+0.022, +0.143] | 15 / 3 / 22 |
| stopwords + título x2 | 0.963 | 0.885 | 0.850 | +0.077 | [+0.025, +0.140] | 15 / 2 / 23 |
| n-gramas (1, 1) + stopwords + stemming + título x2 + max_df 0.5 | 0.950 | 0.884 | 0.869 | +0.075 | [+0.019, +0.141] | 13 / 3 / 24 |
| n-gramas (1, 1) + stopwords + stemming + título x2 | 0.950 | 0.883 | 0.869 | +0.075 | [+0.018, +0.140] | 13 / 4 / 23 |
| n-gramas (1, 1) + stopwords + stemming + max_df 0.5 | 0.963 | 0.882 | 0.863 | +0.074 | [+0.021, +0.136] | 14 / 4 / 22 |
| n-gramas (1, 1) + stopwords + stemming + TF sublineal + título x2 | 0.958 | 0.881 | 0.856 | +0.073 | [+0.024, +0.131] | 13 / 3 / 24 |
| stopwords + título x2 + max_df 0.5 | 0.963 | 0.881 | 0.850 | +0.073 | [+0.020, +0.137] | 14 / 3 / 23 |

### Mejor TF-IDF contra mejor BM25

| Configuración | MRR | nDCG@5 | Recall@5 | Δ nDCG@5 | IC 95 % | Mejora / empeora / igual |
|---|---|---|---|---|---|---|
| TF-IDF: stopwords + stemming + título x2 + max_df 0.5 | 0.963 | 0.896 | 0.877 | +0.088 | [+0.030, +0.158] | 14 / 1 / 25 |
| BM25: BM25(k1=2.0, b=0.4) + stopwords + stemming | 0.944 | 0.872 | 0.856 | +0.064 | [+0.008, +0.131] | 16 / 4 / 20 |

## Qué aporta cada componente (ablación)

Se quita un componente a la vez de la configuración seleccionada. Δ positivo = el componente ayuda.

| Componente | nDCG@5 sin él | Δ al incluirlo | IC 95 % | Mejora / empeora / igual |
|---|---|---|---|---|
| Quitar stopwords | 0.833 | +0.062 | [+0.011, +0.127] | 12 / 6 / 22 |
| Stemming en español | 0.885 | +0.011 | [-0.017, +0.037] | 9 / 5 / 26 |
| Título x2 | 0.886 | +0.009 | [-0.001, +0.023] | 4 / 3 / 33 |

Evidencia sólida (el IC 95 % no incluye 0): Quitar stopwords.
Evidencia débil (el IC incluye 0; el aporte podría ser ruido): Stemming en español, Título x2.

## Validación de la selección

Las consultas se dividen en dos mitades balanceadas por categoría. Se elige la configuración con una mitad y se mide la mejora en la otra, que no intervino en la elección.

| Mitad de prueba | Configuración elegida con la otra mitad | nDCG@5 línea base | nDCG@5 elegida | Δ |
|---|---|---|---|---|
| 1 (20 consultas) | stopwords + stemming + título x2 | 0.798 | 0.856 | +0.057 |
| 2 (20 consultas) | n-gramas (1, 1) + stemming | 0.818 | 0.893 | +0.074 |

Mejora media en datos no vistos: **+0.066** nDCG@5.

## Umbral de score y consultas sin respuesta

Se prueba descartar resultados con score bajo para que las consultas fuera de dominio no devuelvan nada.

| Umbral | nDCG@5 | Recall@5 | MRR | Falsos positivos | Consultas con respuesta que quedan vacías |
|---|---|---|---|---|---|
| 0.0 | 0.895 | 0.877 | 0.963 | 100% | 0 |
| 0.02 | 0.895 | 0.877 | 0.963 | 100% | 0 |
| 0.04 | 0.892 | 0.865 | 0.963 | 100% | 0 |
| 0.06 | 0.853 | 0.802 | 0.938 | 83% | 2 |
| 0.08 | 0.812 | 0.729 | 0.912 | 67% | 3 |
| 0.1 | 0.738 | 0.623 | 0.875 | 50% | 5 |
| 0.12 | 0.657 | 0.535 | 0.800 | 33% | 8 |
| 0.15 | 0.577 | 0.463 | 0.725 | 33% | 11 |
| 0.2 | 0.465 | 0.348 | 0.575 | 17% | 17 |

Mejor score por consulta: las consultas con respuesta van de 0.047 a 0.373 (mediana 0.252); las 6 sin respuesta van de 0.055 a 0.238. Los rangos se traslapan.

**No se adopta ningún umbral:** ninguno reduce los falsos positivos sin degradar la búsqueda.

## Limitaciones

- 40 consultas con respuesta es una muestra pequeña; diferencias de unas milésimas de nDCG@5 no son concluyentes.
- Las consultas y los juicios de relevancia los redactó una sola persona (EVA-01) y no se afinaron en función del buscador.
- La cuadrícula es amplia respecto al tamaño del conjunto de evaluación, por lo que la mejora de la configuración elegida tiende a estar algo inflada; la validación por mitades es la estimación más honesta.
- Ninguna configuración léxica resuelve la brecha de vocabulario (consultas de paráfrasis/sinónimo): requiere búsqueda semántica.
