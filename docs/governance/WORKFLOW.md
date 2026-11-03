# WORKFLOW-2 · Revisión finita y cierre

Política operativa autorizada por el usuario el 2026-11-03 al solicitar revisar y
cambiar la documentación que atasca la entrega. Implementa [AGENTS.md](../../AGENTS.md).
Su espejo canónico está al inicio de [07 · Execution](https://app.notion.com/3ea721d30f858121b441d0ce9b37679c).
Sustituye límites de intentos y procedimientos de revisión anteriores; los snapshots,
FAIL históricos, Acceptance/DoD, dependencias, releases y contratos matemáticos se conservan.
Si los espejos divergen, reconciliar la decisión autorizada; no elegir el texto más permisivo.

## 1. Entrada y alcance

- Iniciar tickets sólo con Estado=Siguiente y HARD Done. Conservar robustez 10 Done
  antes de sensibilidad 9. Una corrección de un ticket iniciado no es un ticket nuevo.
- Preparar un único registro de cierre por ticket: candidato/base, política vigente,
  cada requisito del DoD, evidencia o comprobación necesaria, responsable y estado.
  Puede ser el checklist existente; no crear otro sistema ni duplicar informes.
- El checklist es finito y deriva del contrato. Un nuevo defecto que afecte al DoD
  sí se incorpora con su justificación; una mejora opcional no amplía acceptance.
- Congelar identidad una vez por candidato (patch/fuentes pertinentes) y comprobar
  preservación al terminar. No crear cadenas de manifiestos que sólo validan manifiestos.
  Exigir procedencia suficiente para vincular cada resultado con lo que realmente ejecutó.

## 2. Significado de L3 y roles

- Risk=L3: profundidad de revisión independiente de API, invariantes, errores y
  riesgos del cambio. No significa demostrar ausencia universal de defectos.
- L3 de la pirámide V&V: integración de dominio. Sólo es obligatoria cuando el
  ticket/gate la exige; no se añade a una corrección documental o de tooling.
- Autor implementa; verificador numérico independiente ejecuta/contrasta oráculos
  cuando MATH_VERIFY=ON; revisor L3 independiente del autor evalúa el DoD y riesgos.
  Conservar los roles numérico y L3 separados cuando el contrato los exige.
- Primary integra las conclusiones y decide el cierre administrativo. No sustituye
  una verificación independiente faltante ni autoaprueba su propia implementación.
- Una corrección sólo documental se revisa por exactitud, enlaces y efecto en el
  usuario; no exige nuevas pruebas Rust o numéricas salvo que cambie su significado.

## 3. Evidencia proporcional y reutilizable

- Reutilizar pruebas/reviews si siguen vinculadas al candidato, inputs, oráculo,
  configuración y entorno relevantes. Documentar por qué el delta no las invalida.
  Evidencia reutilizada conserva fecha/autor; nunca se declara recién ejecutada.
- Rerun por cambio que afecte al resultado, fallo relevante, procedencia insuficiente
  o gate explícito. El número de ronda o un cambio editorial no son motivos de rerun.
- Revisar resultados originales necesarios para el requisito, mediante comprobación
  determinista cuando proceda; no exigir relectura manual de toda la historia duplicada.
- Conservar fallos del harness y corregir su causa. Si invalidan un gate requerido,
  repetirlo de forma segura; si no lo invalidan, registrar el límite y continuar.
- No repetir estrés inseguro. No cambiar oráculos, fixtures, umbrales o expectativas
  para obtener PASS; un cambio matemático requiere decisión explícita separada.
- NOT_RUN/UNAVAILABLE de un gate obligatorio impide cierre. Si el contrato lo hace
  condicional (p. ej. runtime donde esté soportado), documentar condición, evidencia
  de disponibilidad y límite; nunca presentar modelo/cross-compile como runtime.
  El revisor juzga la aplicabilidad; no se crea una dispensa automática por falta de herramienta.

## 4. Hallazgos y resultado de revisión

- Defecto bloqueante: incumplimiento concreto de DoD/contrato, con ubicación,
  consecuencia y reproducción o razonamiento verificable. Corregir y revisar ese delta.
- Brecha de evidencia: requisito obligatorio aún sin respaldo válido. Indicar
  exactamente qué falta, quién lo completa y la acción mínima; no llamarla defecto de código.
- Observación no bloqueante: mejora o límite que no incumple acceptance; justificar
  por qué no bloquea y conservarlo sin inventar tickets ni gates nuevos.
- PASS/PASS_WITH_FINDINGS: alcance asignado cubierto y cero bloqueantes abiertos.
  FAIL: requisito incumplido. INCOMPLETE/PROVISIONAL: cobertura pendiente, enumerada.
  CANCELLED o un turno terminado no son aceptación ni prueba de defecto.
- Una subauditoría declara su alcance y no se presenta como aceptación global.
  El revisor responsable L3 puede adoptar evidencia de subauditorías y emitir un
  dictamen por requisito sin rehacer sus cálculos; el primary conserva esa atribución.
- Una vez cubiertos los requisitos por revisores independientes y resueltos los
  bloqueantes, primary consolida el cierre. No se añade un revisor del revisor ni
  otra revisión global por costumbre. Si falta un dictamen, pedir sólo ese dictamen.

## 5. Correcciones y salida

- Sin máximo artificial de intentos. Tras cada resultado incompleto, primary
  diagnostica la causa y asigna sólo el pendiente con un entregable verificable.
  No repetir el mismo brief ni lanzar otra campaña completa sin causa.
- Si no hubo progreso, reducir/reasignar el trabajo; comunicar el bloqueo preciso.
  Pedir decisión humana sólo por scope/acceptance/compatibilidad, permiso reservado
  o dato/acceso externo indispensable. No por contador, etiqueta o incertidumbre genérica.
- Cierre de código: DoD cubierto, gates aplicables aprobados, revisión independiente
  completa, integración local por primary, checks pertinentes del árbol combinado,
  SHA y evidencia registrados y actualización canónica. La revisión del delta no
  elimina los checks combinados exigidos. Tickets governance-only usan su artefacto
  canónico y validación correspondiente; no inventar commits o pruebas Rust para ellos.
- CI hospedado, push/merge/publicación, tag y pin siguen sujetos a autorización
  específica. Si son parte del DoD permanecen pendientes hasta cumplir ese gate;
  si son otra fase, informar por separado sin fingir una release.

## 6. Documentación vigente e historia

- Consultar primero la política vigente, el ticket y su registro de cierre; abrir
  antecedentes sólo cuando expliquen un requisito o hallazgo pendiente.
- Encabezar páginas acumulativas con la política vigente y marcar snapshots como
  históricos. Las propiedades vivas de Notion son la fuente del conteo actual.
- Aplicación inmediata: EVD002 necesita corregir las instrucciones que apuntan a
  reportes viejos y completar controles/recibos pendientes; SAFE001 necesita completar
  recibos y dictamen L3 por DoD utilizando la semántica y oráculos ya revisados.
  Esto no acepta candidatos, no borra diagnósticos IGD+ ni acredita runtime i686.
