from llm import _build_models
for m in _build_models("smart"):
    try:
        print(m.model_name, "->", m.invoke("Say hi").content)
    except Exception as e:
        print(m.model_name, "-> FAILED:", type(e).__name__, str(e)[:150])