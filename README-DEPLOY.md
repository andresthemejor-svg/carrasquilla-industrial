# Guias Carrasquilla Industrial — versión web

Esta versión está preparada para publicarse como aplicación web Python.

## Contenido
- `guia_app.py`: servidor y API.
- `public/index.html`: portal de estudiantes.
- `public/docente.html`: panel docente.
- `public/app.js`: lógica del sitio y 96 salones.
- `public/styles.css`: estilos.
- `render.yaml`: configuración para Render.

## Publicación rápida con Render
1. Sube esta carpeta a un repositorio de GitHub.
2. En Render crea un **Web Service** desde ese repositorio.
3. Usa `python guia_app.py` como Start Command.
4. Configura las variables `ADMIN_USER` y `ADMIN_PASSWORD`.
5. Render te entregará una dirección `https://...onrender.com`.

## Importante sobre los datos
La aplicación actual guarda docentes, guías y archivos subidos en el sistema de archivos local (`datos_guias/` y `uploads/`). En un hosting web con almacenamiento efímero, esos datos pueden perderse después de ciertos reinicios o despliegues. Para uso institucional permanente se recomienda migrar los datos y archivos a una base de datos/almacenamiento persistente.
