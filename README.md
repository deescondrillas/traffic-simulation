# Traffic-Simulation

---

```
                                                                                         
                                                                                         
                .o.oOo.o.o.oOo.o.o.oOo.o.o.oOo.o.o.oOo.o.o.oOo.o.o.oOo.o.o.oOo.o.        
              'YS000$000S000$000S000$000S000$000S000$000S000$000S000$000S000$000SY'      
               'TP'YTP'YTP'YTP'YTP'YTP'YTP'YTP'YTP'YTP'YTP'YTP'YTP'YTP'YTP'YTP'YT'       
                |(*)|(*)|(*)|(*)|(*)|(*)|(*)|(*)|(*)|(*)|(*)|(*)|(*)|(*)|(*)|(*)|        
                lb.dlb.dlb.dlb.dlb.dlb.dlb.dlb.dlb.dlb.dlb.dlb.dlb.dlb.dlb.dlb.dl        
             'YS$SSS$SSS$SSS$SSS$SSS$SSS$SSS$SSS$SSS$SSS$SSS$SSS$SSS$SSS$SSS$SSS$SY'     
               'Y^0^0^0^0^0^0^0^0^0^0^0^0^0^0^0^0^0^0^0^0^0^0^0^0^0^0^0^0^0^0^0^Y'       
                [d0bd0bd0bd0bd0bd0bd0bd0bd0bd0bd0bd0bd0bd0bd0bd0bd0bd0bd0bd0bd0b]        
                [Y0PY0PY0PY0PY0PY0PY0PY0PY0PY0PY0PY0PY0PY0PY0PY0PY0PY0PY0PY0PY0P]        
                 HTHHTHHTHHTHHTHHTHHTHHTHHTHHTHHTHHTHHTHHTHHTHHTHHTHHTHHTHHTHHTH         
                 HTHTHTHTHTHTHTHTHTHidbdbdbdbdbYHYdbdbdbdbdbiHTHTHTHTHTHTHTHTHTH         
                 H.================.idbdbdbPºº"""""ººYdbdbdbi.================.H         
                 H||d0bd0bdbd0bd0b||idbdPº             ºYbdbi||d0bd0bdbd0bd0b||H         
                 H||Y0PY0PYPY0PY0P||idP'                 'Ybi||Y0PY0PYPY0PY0P||H         
                 H'================'HP                     YH'================'H         
                 HTHTHTHTHTHTHTHTHTHT'                     'THTHTHTHTHTHTHTHTHTH         
                YS$SSS$SSS$SSS$SSS$SSY                     YSS$SSS$SSS$SSS$SSS$SY        
                 H^TT^TT^TTTT^TT^TT^H                       H^TT^TT^TTTT^TT^TT^H         
                 HTHTHTHT'db'THTHTHTH                       HTHTHTHT'db'THTHTHTH         
                 HTHHT'dbo$$odb'THHTH                       HTHHT'dbo$$odb'THHTH         
                 HTHTH CsRGuRoD HTHTH                       HTHTH CsRGuRoD HTHTH         
                 HTHHT.dBaRijGb.THHTH                       HTHHT.dBaRijGb.THHTH         
                 HTHT dJTuTqaGBb THTH                       HTHT dJTuTqaGBb THTH         
                 HTHH.YGDfwPoOCP.HHTH                       HTHH.YGDfwPoOCP.HHTH         
                'YSS$SiS$SSSS$SiS$SSY'                     'YSS$SiS$SSSS$SiS$SSY'        
                 HTTT^iTT^TT^TTi^TTTH                       HTTT^iTT^TT^TTi^TTTH         
                .HTHTHiHTHTTHTHiHTHTH.                     .HTHTHiHTHTTHTHiHTHTH.        
                d$SS$SiS$SSSS$SiS$SS$b                     d$SS$SiS$SSSS$SiS$SS$b        
                                                                                         
                                                                                         
```

---

## Requisitos
```
agentpy==0.1.5
pygame==2.6.1
matplotlib
PyOpenGL
numpy
```
---

## Estructura
```diff
  📂 root
  ├— README.md
  ├— config.py
  ├— main.py
  │
  ├— 📂 agents
  │  ├— car_agent.py
  │  ├— game_theory.py
  │  └— traffic_light.py
  │
  ├— 📂 environment
  │  ├— city_model.py
  │  └— road_network.py
  │
  ├— 📂 visual
  │  ├— objloader.py
  │  ├— renderer.py
  │  └— sky.py
  │
  ├— 📂 training
  │  ├— coalitions.ipynb
  │  ├— train.ipynb
  │  └— training.json
  │
  └— 📂 assets
     ├— 📁 arc_de_triomphe
     ├— 📁 traffic_light
     └— 📁 car
```

---

## Componentes
```mermaid
flowchart TD
  config["config.py<br/>tablero de parámetros"]
  main["main.py<br/>ventana y ciclo a paso fijo"]
  train["train.ipynb<br/>curso de manejo"]
  json[("training.json<br/>conteos de cada conductor")]

  subgraph environment
    model["CityModel<br/>arbitra encuentros y avanza el paso<br/><i>viajes, esperas, jugadas CC · A · B · DD</i>"]
    net["RoadNetwork<br/>anillos antihorarios desde su punto más al este<br/><i>radio = vuelta · recta · vuelta</i><br/><i>Lane: pieces, exits, stop_s</i>"]
    index["LaneIndex<br/>foto de cada carril ordenada por s"]
  end

  subgraph agents
    car["CarAgent<br/>IDM + máquina de estados<br/><i>(lane_id, s, v) · street → goal</i><br/><i>DRIVING · YIELDING · STOPPED · CHANGING_LANE</i><br/><i>carril por calles: 2-5-8-10</i>"]
    light["TrafficLightAgent<br/>semáforo BDI<br/><i>fases RING / MERGE</i>"]
    head["TrafficLight<br/>cabeza que se dibuja"]
    game["game_theory<br/>juego ficticio y Shapley<br/><i>A circula, B se integra</i><br/><i>counts[rol][acción] → mejor respuesta</i><br/><i>verde ∝ φ de cada fase</i>"]
  end

  subgraph visual
    renderer["CityRenderer<br/>mapa, coches y semáforos"]
    camera["Camera<br/>vistas 1–5"]
    sky["Sky<br/>cielo, techos y niebla"]
    obj["OBJ<br/>carga de modelos"]
  end

  config -.-> model & car & light & renderer
  train --> json --> model
  main -->|sim_step| model
  main --> camera & renderer
  model --> net & index & car & light
  car -->|lee| index
  car <-->|"INFORM merge_action"| car
  car -->|"INFORM approach"| light
  car -->|"play, belief"| game
  light -->|green_split| game
  light -->|set_state| head
  renderer -->|lee| car & head
  camera -->|sigue| car
  renderer --> sky & obj
```