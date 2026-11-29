"""Red de médicos dibujada como grafo interactivo.

Usa el componente streamlit-agraph (vis-network). Cada nodo es un médico; el
color indica el grado de separación (tú, 1.º, 2.º...), la etiqueta muestra la
especialidad y al pasar el cursor aparecen los hospitales. Hacer clic en un
nodo lo devuelve a Python para mostrar su ficha y la ruta hasta él.
"""
from __future__ import annotations

import math
from collections import deque

import streamlit as st
import json

import streamlit_agraph
from streamlit_agraph import Edge, Node

from . import tema

# Del más cercano al más lejano: el centro en tinta, luego azules que se aclaran.
COLOR_NIVEL = {0: tema.TINTA, 1: tema.AZUL, 2: "#5B78D6", 3: "#93A8E6", 4: "#C3CFF1"}
TAMANO_NIVEL = {0: 30, 1: 20, 2: 16, 3: 14, 4: 13}
RADIO_ANILLO = 210
NOMBRE_NIVEL = {0: "Tú", 1: "1.er grado", 2: "2.º grado", 3: "3.er grado", 4: "4.º grado"}
GRIS = "#C9D1CE"


def _corto(nombre: str) -> str:
    """'Ana María López Pérez' -> 'Ana López' para que la etiqueta no tape el grafo."""
    partes = [p for p in nombre.split() if not p.endswith(".")]   # quita "Dr(a)."
    if len(partes) <= 2:
        return " ".join(partes)
    return f"{partes[0]} {partes[-2]}"


def hospitales(m: dict) -> list[str]:
    return list(dict.fromkeys(u.get("hospital", "") for u in m.get("ubicaciones") or [] if u.get("hospital")))


def ruta(grafo: dict, desde: int, hasta: int) -> list[int]:
    """Camino más corto entre dos médicos dentro del grafo (BFS, sin importar dirección)."""
    vecinos: dict[int, set[int]] = {}
    for a in grafo["aristas"]:
        vecinos.setdefault(a["de"], set()).add(a["a"])
        vecinos.setdefault(a["a"], set()).add(a["de"])
    previo: dict[int, int | None] = {desde: None}
    cola = deque([desde])
    while cola:
        x = cola.popleft()
        if x == hasta:
            break
        for y in sorted(vecinos.get(x, ())):
            if y not in previo:
                previo[y] = x
                cola.append(y)
    if hasta not in previo:
        return []
    camino = [hasta]
    while previo[camino[-1]] is not None:
        camino.append(previo[camino[-1]])
    return camino[::-1]


def posiciones_en_anillos(grafo: dict) -> dict[int, tuple[float, float]]:
    """Coloca al centro al médico y a cada grado en un anillo concéntrico.

    Los nodos de un anillo se ordenan por el ángulo promedio de sus vecinos
    del anillo anterior, para que cada médico quede cerca de quien lo conecta
    y se crucen menos aristas.
    """
    vecinos: dict[int, set[int]] = {}
    for a in grafo["aristas"]:
        vecinos.setdefault(a["de"], set()).add(a["a"])
        vecinos.setdefault(a["a"], set()).add(a["de"])
    por_nivel: dict[int, list[dict]] = {}
    for m in grafo["nodos"]:
        por_nivel.setdefault(m["nivel"], []).append(m)
    angulo: dict[int, float] = {}
    pos: dict[int, tuple[float, float]] = {}
    for nivel in sorted(por_nivel):
        grupo = por_nivel[nivel]
        if nivel == 0:
            for m in grupo:
                angulo[m["_id"]], pos[m["_id"]] = 0.0, (0.0, 0.0)
            continue

        def clave(m: dict) -> tuple[float, str]:
            padres = [angulo[v] for v in vecinos.get(m["_id"], ()) if v in angulo]
            if not padres:
                return (math.pi, m["nombre"])
            # promedio circular para que 350° y 10° den 0°, no 180°
            x = sum(math.cos(t) for t in padres)
            y = sum(math.sin(t) for t in padres)
            return (math.atan2(y, x) % (2 * math.pi), m["nombre"])

        grupo = sorted(grupo, key=clave)
        radio = RADIO_ANILLO * nivel
        # Si el anillo se llena, se separa un poco más para que no se encimen.
        radio = max(radio, len(grupo) * 46 / (2 * math.pi))
        desfase = clave(grupo[0])[0] if nivel > 1 else -math.pi / 2
        for i, m in enumerate(grupo):
            t = desfase + 2 * math.pi * i / len(grupo)
            angulo[m["_id"]] = t % (2 * math.pi)
            pos[m["_id"]] = (radio * math.cos(t), radio * math.sin(t))
    return pos


def leyenda(niveles: int) -> None:
    puntos = "".join(
        f'<span style="display:inline-flex;align-items:center;gap:6px;margin-right:16px">'
        f'<span style="width:12px;height:12px;border-radius:50%;background:{COLOR_NIVEL[n]};'
        f'display:inline-block"></span>{NOMBRE_NIVEL[n]}</span>'
        for n in range(niveles + 1)
    )
    lineas = (f'<span style="margin-right:16px">── colega</span>'
              f'<span style="margin-right:16px">⟶ refiere a</span>'
              f'<span style="display:inline-flex;align-items:center;gap:6px">'
              f'<span style="width:12px;height:12px;border-radius:50%;background:{GRIS};display:inline-block">'
              f'</span>no coincide con el filtro</span>')
    st.markdown(f'<div style="font-size:0.85rem;color:{tema.TINTA_SUAVE};line-height:2">{puntos}<br>{lineas}</div>',
                unsafe_allow_html=True)


def dibujar(grafo: dict, coincide=None, anillos: bool = True, altura: int = 620,
            clave: str = "grafo_red") -> int | None:
    """Dibuja el grafo y devuelve el id del médico al que se le hizo clic.

    coincide(m) -> bool permite atenuar los nodos que no pasan un filtro sin
    quitarlos (quitarlos dejaría a otros médicos desconectados del centro).
    """
    nodos, aristas = [], []
    pos = posiciones_en_anillos(grafo) if anillos else {}
    for m in grafo["nodos"]:
        n = min(m["nivel"], 4)
        activo = coincide is None or m["nivel"] == 0 or coincide(m)
        esp = ", ".join(m.get("especialidades") or [])
        hosp = hospitales(m)
        color = COLOR_NIVEL[n] if activo else GRIS
        nodos.append(Node(
            id=m["_id"],
            label=f"{_corto(m['nombre'])}\n{(m.get('especialidades') or [''])[0]}",
            title=f"{m['nombre']}\n{NOMBRE_NIVEL[n]}\n{esp}\n" + ("\n".join(hosp) if hosp else "Sin hospital"),
            size=TAMANO_NIVEL[n],
            color={"background": color, "border": "#FFFFFF" if n else tema.AZUL,
                   "highlight": {"background": color, "border": tema.TINTA}},
            borderWidth=3 if n == 0 else 1.5,
            font={"color": tema.TINTA if activo else "#9AA5A1", "size": 17 if n else 20,
                  "face": "Atkinson Hyperlegible Next, sans-serif", "strokeWidth": 4, "strokeColor": "#FFFFFF"},
            **({"x": pos[m["_id"]][0], "y": pos[m["_id"]][1]} if m["_id"] in pos else {}),
        ))
    for a in grafo["aristas"]:
        refiere = a["tipo"] == "refiere_a"
        aristas.append(Edge(
            source=a["de"], target=a["a"],
            color={"color": tema.AZUL if refiere else "#AEB8B5", "opacity": 0.85 if refiere else 0.6},
            width=1.6 if refiere else 1,
            dashes=refiere,
            arrows={"to": {"enabled": refiere, "scaleFactor": 0.6}},
            title="refiere a" if refiere else "colega",
            smooth={"enabled": not anillos, "type": "continuous"},
        ))
    # Opciones de vis-network (https://visjs.github.io/vis-network/docs/network/).
    config = {
        "height": f"{altura}px", "width": "100%",
        "physics": {"enabled": not anillos, "solver": "forceAtlas2Based", "minVelocity": 0.75,
                    "stabilization": {"enabled": True, "fit": True}},
        "layout": {"hierarchical": {"enabled": False}},
        "interaction": {"hover": True, "tooltipDelay": 120, "zoomView": True},
    }
    with st.container(border=True):
        # Se llama al componente con una clave fija (agraph() no la acepta) para que
        # Streamlit conserve el médico elegido entre recargas de la página.
        elegido = streamlit_agraph._agraph(
            data=json.dumps({"nodes": [n.to_dict() for n in nodos], "edges": [e.to_dict() for e in aristas]}),
            config=json.dumps(config), key=clave, default=None)
    try:
        return int(elegido) if elegido is not None else None
    except (TypeError, ValueError):
        return None
