import uvicorn

def start():
    """Dev server. Schema: run `python manage.py db upgrade` first."""
    uvicorn.run("toolsauto.main:app", host="0.0.0.0", port=8000, reload=True)

if __name__ == "__main__":
    start()
