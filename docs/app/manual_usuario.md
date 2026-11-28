# Manual de usuario · MediRed

MediRed es el expediente médico electrónico de una red de consultorios. Se usa desde el navegador;
cada persona entra con su usuario y ve solo las pantallas de su rol.

## Entrar y salir

1. Abre la dirección de la app y escribe tu usuario y contraseña.
2. Tras 5 intentos fallidos, el inicio de sesión se bloquea 60 segundos.
3. *Inicio* muestra con qué usuario de base de datos estás conectado y si la conexión va cifrada.
4. *Cerrar sesión* (menú izquierdo) borra tu sesión del navegador.

Usuarios de demostración: `admin`, `recepcion1`, `recepcion2`, `dr.lopez` (Cardiología) y
`dr.<primer apellido>` para cada médico. La contraseña la entrega el equipo.

## Recepción

**Pacientes.** Busca por CURP, apellidos o nombre. *Registrar paciente* da de alta en PostgreSQL y
crea el expediente vacío en MongoDB. Selecciona un renglón para editar sus datos y ver sus citas.

**Agendar cita.**
1. Escribe la CURP o apellidos del paciente y elígelo.
2. Elige especialidad, médico, consultorio y fecha. Debajo aparecen los días en que atiende.
3. Elige un hueco libre y escribe el motivo. Pulsa *Agendar*.
4. Si otra recepcionista tomó ese hueco un instante antes, verás «Horario ya ocupado» y la lista
   de huecos que siguen libres. Elige otro.

**Agenda del día.** Elige el día (y opcionalmente el médico). Selecciona una cita para
*Confirmar*, *Cancelar*, marcar *No asistió* o *Reprogramar*. Si alguien más cambió esa cita
mientras la tenías abierta, verás «El registro cambió mientras lo editabas»: pulsa *Recargar*.

**Cobros.** Arriba aparecen las citas atendidas sin cobrar. Selecciona una, captura monto y
método de pago y pulsa *Registrar cobro*. Una cita solo se cobra una vez. Abajo está el historial
de cobros por rango de fechas.

**Referencias aceptadas.** Pacientes que un médico refirió a otro y que ya fueron aceptados.
Selecciona uno, elige consultorio, fecha y hueco, y pulsa *Agendar cita de la referencia*.

## Médico

**Mi agenda.** Tus citas del día (solo las tuyas). Selecciona una y pulsa *Atender*, o *No
asistió*. Si alguna nota quedó «pendiente de sincronizar», aparece un aviso con *Reintentar*.

**Atender consulta.**
1. Se abre el expediente del paciente: alergias en rojo, antecedentes e historial.
2. *Antecedentes* permite editar alergias, enfermedades crónicas (con CIE-10), cirugías,
   antecedentes familiares y tipo de sangre.
3. Captura signos vitales, la nota SOAP (las cuatro secciones son obligatorias), al menos un
   diagnóstico CIE-10, la receta, los estudios y los campos propios de tu especialidad
   (por ejemplo, `fraccion_eyeccion` en cardiología).
4. *Guardar nota* guarda la consulta y marca la cita como atendida.
5. Una nota no se borra: en el historial usa *Corregir nota* y se guarda una versión nueva; la
   anterior queda como «reemplazada».

**Expedientes.** *Mis pacientes* lista los expedientes a los que tienes acceso (los atendiste o te
los refirieron). Si intentas abrir otro, la app lo niega y deja constancia en la bitácora.

**Referencias.** *Nueva referencia*: elige paciente, médico de tu red, urgencia y motivo.
*Recibidas*: acepta (obtienes acceso al expediente) o rechaza con motivo. *Enviadas*: estado de
las que mandaste.

**Mi red.** Tus contactos hasta 4 niveles, filtrables por especialidad y hospital; *Buscar
especialista* por especialidad y hospital; *Conectar* para agregar un colega.

## Administrador

**Catálogos.** Médicos (alta con especialidades), horarios por médico, hospitales, consultorios y
especialidades. Al dar de alta un médico o cambiar horarios, su perfil se copia a la red.

**Usuarios.** Crea usuarios (contraseña de al menos 8 caracteres) y actívalos o desactívalos.

**Reportes.** Ingresos por día, citas por especialidad y pacientes por diagnóstico (sin datos
personales).

**Bitácora.** Quién leyó o modificó qué expediente y cuándo; filtra por paciente, usuario o
acción. Nadie puede editarla ni borrarla.

**Respaldos.** *Respaldar ahora* respalda ambas bases en menos de un minuto; la tabla muestra
cada respaldo (programado o manual), su archivo, tamaño, destino y estado.

## Laboratorio de seguridad (todos los roles)

*Ejecutar todas las pruebas* intenta 12 operaciones fijas con tu usuario de base de datos y
muestra cuáles permite y cuáles niega cada base. Ninguna prueba cambia datos. Entra con otro rol y
repite para comparar.

## Mensajes frecuentes

| Mensaje | Qué significa | Qué hacer |
| --- | --- | --- |
| Horario ya ocupado | Otra persona agendó ese hueco antes | Elige otro de la lista |
| Fuera del horario del médico | El médico no atiende a esa hora en ese consultorio | Cambia hora o consultorio |
| El registro cambió mientras lo editabas | Alguien guardó antes que tú | Recarga y vuelve a aplicar tu cambio |
| Permiso denegado por la base de datos | Tu rol no puede hacer eso | Pide a quien tenga el rol adecuado |
| Tu sesión expiró | Pasaron 12 horas | Cierra sesión y vuelve a entrar |
| Sin conexión con la base de datos | La base no respondió | Espera un momento y reintenta |
