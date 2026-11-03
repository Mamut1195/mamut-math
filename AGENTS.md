# AGENTS.md — MAMUT Math (constitución operativa del repo)

> Este archivo define las reglas operativas de MAMUT Math. El runtime activo
> de T3/Codex y las instrucciones explícitas del usuario determinan identidad,
> modelos, herramientas y permisos. Comprobar las capacidades reales de la sesión;
> no asumir que la configuración histórica de OpenCode está activa.

## 1. Purpose

MAMUT Math es una librería Rust compartida y domain-agnostic para capacidades
matemáticas reutilizables por productos MAMUT de ingeniería:

- optimización;
- Pareto / NSGA-III;
- sensibilidad;
- gradientes;
- optimización local;
- composición híbrida;
- contratos reproducibles de evidencia.

No es una librería científica general.

## 2. Canonical governance

- Notion **MAMUT Math — Optimization & Sensitivity Library** y su base
  **MAMUT Math · Tickets** son canónicos para scope, DAG, estado, dependencias,
  release y acceptance.
- Sólo `Estado = Siguiente` puede iniciarse.
- Dependencias HARD deben estar `Done`.
- El execution snapshot de un ticket queda congelado al iniciarse.
- No inventar tickets ni adelantar releases.
- Registrar cambios autorizados de alcance o workflow mediante addenda; conservar
  los snapshots y resultados anteriores. Una política nueva no convierte un FAIL
  previo en PASS ni elimina sus hallazgos.

## 3. Ownership

MAMUT Math PUEDE poseer:

- mathematical contracts genéricos;
- optimization abstractions;
- Pareto / NSGA-III genérico;
- sensitivity;
- gradient/local optimization;
- linear algebra ports;
- hybrid composition;
- reproducibility/evidence contracts.

MAMUT Math NO posee:

- hidráulica, estructuras, geotecnia;
- ecuaciones específicas de dominio;
- NEC/ACI/normativa;
- política de unidades de cada dominio;
- EPANET/OpenSees/Robot/CalculiX semantics;
- UI, billing, Harness orchestration.

## 4. Architecture invariants

- API pública MAMUT-owned.
- Tipos de terceros no pueden filtrarse a contratos públicos estables.
- V0.x usa `f64` canónico.
- Backends reemplazables mediante traits/ports.
- Sin Python runtime en producción.
- Python/JAX/DEAP/pymoo pueden utilizarse como oráculos offline/research.
- Gradientes no sustituyen Pareto.
- Domain adapters deben mantenerse finos.
- No big-bang migration.
- El optimizador Hydraulics existente sigue siendo autoridad hasta que el gate
  E2E correspondiente apruebe su sustitución.

## 5. Execution / Git

- Ticket que modifica repo/código → branch/worktree aislado obligatorio.
- Ticket governance/research/architecture-only que explícitamente prohíba
  Git writes → NO crear repo, branch ni worktree artificialmente; puede
  ejecutarse sin repo Git inicializado.
- Un ticket por executor/worktree.
- Implementers no hacen commit/push/merge.
- El primary controla integración y cierre.
- El primary puede realizar los cambios operativos pedidos directamente por el
  usuario, como este archivo, en la rama aislada autorizada y en un commit
  separado, sin inventar un ticket artificial.
- Preservar cambios ajenos y el root original dirty. No ejecutar
  reset/clean/stash/prune/rebase/force ni descartar trabajo como parte de la
  recuperación de una tarea.

### Correcciones y revisión

- Aplicar [WORKFLOW-2: revisión y cierre](docs/governance/WORKFLOW.md), autorizado
  el 2026-11-03. Sustituye reglas históricas de intentos y revisión del workflow;
  no sustituye Acceptance/DoD, compatibilidad ni resultados congelados.
- Un FAIL de un gate obligatorio vigente impide aceptar o integrar ese candidato.
  Un fallo histórico, de infraestructura o un diagnóstico fuera de acceptance se
  conserva y se adjudica por su efecto concreto; no es un veto global automático.
  El primary continúa las
  correcciones y verificaciones necesarias dentro del alcance ya autorizado;
  no existe un máximo fijo de intentos que obligue a pedir permiso nuevamente.
- Cada corrección debe responder a hallazgos concretos, conservar el caso que
  falla y volver a ejecutar los checks pertinentes. Congelar patch y hashes de
  fuente de cada candidato revisado; distinguir ejecuciones nuevas de evidencia
  anterior. No alterar expectativas, oráculos o umbrales para fabricar PASS.
- Mantener revisión independiente del autor. `MATH_VERIFY=ON` exige verificación
  numérica independiente y los gates L3 aplicables sobre el candidato corregido.
  Ni el primary ni un subagente pueden autoaprobar código por haberlo escrito.
- `Risk=L3` exige revisión independiente de riesgo; `L3 · Domain integration`
  nombra una capa de pruebas distinta, exigible sólo por el alcance del ticket.
  La revisión cubre un checklist finito derivado del DoD, no toda la historia.
- Reutilizar evidencia válida de partes no afectadas y revisar el delta. Una
  entrega PROVISIONAL enumera requisitos pendientes, evidencia faltante y próximo
  paso; el primary consolida dictámenes independientes, sin otra revisión genérica.
- Conservar el historial de rondas, errores y límites. Una respuesta sin cambios
  ni verificaciones nuevas no es progreso. Si un executor se estanca, el primary
  diagnostica la causa, reduce el trabajo o reasigna dentro del routing autorizado;
  no repite delegaciones idénticas sin analizar el fallo.
- `HUMAN_DECISION_REQUIRED` se usa cuando hace falta una decisión real del usuario:
  ampliar scope/acceptance, cambiar compatibilidad o política matemática aprobada,
  autorizar una acción reservada, o resolver un dato/acceso externo indispensable.
  No se activa por el número de correcciones ni por una etiqueta del subagente.
- Antes de una nueva ronda, registrar la política y el base/candidato reales que
  la rigen. Los contratos históricos conservan su significado; un cambio explícito
  del usuario puede sustituir su límite operativo sin reescribirlos.

### Delegación T3

- Descubrir providers/modelos con `orchestrator_capabilities` antes de asignar.
  Para código que necesita checkout propio, usar `delegate_task` con
  `isolation: "worktree"`, partiendo del commit local del primary; los cambios
  sin commit no se copian. Confirmar HEAD/branch/scope antes de escribir.
- Guardar `taskId`, `clientRequestId`, modelo y recibo. Usar `task_status` para
  leer resultados y `task_cancel` cuando sea necesario. Las tareas asíncronas
  notifican al primary; no crear watchers ni bucles de polling.
- Cada review/re-review es una nueva `delegate_task` con el brief original,
  hallazgos, respuestas y objeciones pendientes. No usar `t3_thread_send` al
  `childThreadId` como continuación de revisión ni crear threads top-level para
  sustituir subagentes.
- Reviews de solo lectura pueden usar checkout compartido con infraestructura
  externa, sin editar fuentes, fixtures, Git ni governance. Serializar ownership
  compartido, contratos, manifiestos, lockfiles e integración. Máximo cinco
  executors activos incluyendo el primary.

## 6. Model routing

- Usar los IDs y opciones disponibles en el catálogo activo de T3. La asignación
  por ticket indicada por el usuario prevalece sobre las preferencias siguientes.
- Codex `gpt-6.1-terra`, reasoning `high`: arquitectura, API pública, estado
  complejo, correcciones Rust amplias, ports e integración; revisión L3 en un
  executor independiente del autor.
- Codex `gpt-6.1-sol`, reasoning `high`: implementación acotada, tests, corpus,
  rendimiento y automatización; verificación numérica en un executor independiente.
- Estos roles no prueban disponibilidad. Comprobar provider/modelo/opciones y
  permisos antes del despacho; no anunciar una ejecución de un modelo ausente
  ni sustituir silenciosamente una asignación explícita del usuario.
- No llamar modelos adicionales cuando una herramienta determinista pueda
  resolver la cuestión.

## 7. Evidence hierarchy

Preferir, en orden:

1. fuente matemática/ingenieril verificable;
2. oracle independiente;
3. tests/evidencia de máquina;
4. review LLM;
5. opinión del implementer.

- Un PASS de un LLM jamás sustituye tests/oráculos exigidos.
- `MATH_VERIFY=ON` requiere verificación numérica independiente. Su evidencia se
  reutiliza si el cambio no afecta a código, entradas, oráculo ni entorno relevante;
  corregir documentación no inicia por sí solo otra campaña numérica.
- Para algoritmos estocásticos usar seeds, corpus y métricas
  estadísticas/de calidad; no aceptación visual o subjetiva.

## 8. Tools

- Para relaciones del repo, preferir CodeGraph si está disponible e indexado.
  Si no lo está, registrar el límite y usar `rg` e inspección de fuentes; no
  inicializar índices ni bloquear/reintentar indefinidamente fuera del scope.
- Wolfram es herramienta de cálculo, no autoridad normativa.
- `mamut-math` primary es el único escritor de governance/Notion.
- Los subagentes devuelven propuestas/evidencia y no alteran Notion.
- Engram/memoria durable sólo con autorización y herramientas realmente
  disponibles, respetando los permisos de la sesión; no guardar ruido transitorio.

## 9. Gates locales y límites de autorización

- Ejecutar los checks requeridos y registrar VERIFIED/FAILED/NOT RUN/UNAVAILABLE
  con comandos, salidas, versión, inputs y hashes pertinentes. Un reporte parcial
  o un despacho de agente no es una integración ni una aceptación.
- Antes de selectores amplios de tests ignorados, listar y comprobar que no
  seleccionen regeneradores. Verificación consume referencias inmutables;
  generación es explícita, separada y su adopción requiere revisión.
- No sustituir runtime de 32 bits por cross-compile/modelo, ni calidad estocástica
  de la sesión pública por resultados de otro harness. Mantener límites y fallos
  de herramientas/oráculos visibles.
- Para V0.2 se conserva la barrera autorizada: diez tickets de robustez Done antes
  de iniciar los nueve de sensibilidad. HARD Done y Estado Siguiente siguen siendo
  requisitos para ejecutar tickets.
- Corrección, pruebas locales e integración local aprobadas pueden continuar sin
  pedir permiso por cada intento. Nueva activación de CI hospedado, gasto de su
  cuota, push/merge/publicación o cambio del tag V0.1/pin consumidor requieren
  autorización específica; esta política no los habilita.
