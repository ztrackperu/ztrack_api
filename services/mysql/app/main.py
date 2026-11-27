import uvicorn

if __name__ == "__main__":
    # Desarrollo local (fuera de Docker). En contenedor usa el CMD del Dockerfile.
    uvicorn.run("server.app:app", host="0.0.0.0", port=9010, reload=False)
