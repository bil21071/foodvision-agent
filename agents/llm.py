"""LLM factory: local Llama 3.1 via Ollama (private, free) or GPT-4o-mini via OpenAI."""
import json, re

import config

# JSON schema of a meal plan. Ollama (0.5+) constrains the model's output to it, so the reply is always
# parseable JSON with a "recipes" list; OpenAI gets plain JSON mode.
PLAN_SCHEMA = {
    "type": "object",
    "properties": {"recipes": {"type": "array", "items": {
        "type": "object",
        "properties": {"title": {"type": "string"},
                       "uses_urgent": {"type": "array", "items": {"type": "string"}},
                       "ingredients": {"type": "array", "items": {"type": "string"}},
                       "steps": {"type": "array", "items": {"type": "string"}}},
        "required": ["title", "uses_urgent", "ingredients", "steps"]}}},
    "required": ["recipes"],
}


def get_chat_model(temperature: float = config.LLM_TEMPERATURE):
    if config.LLM_PROVIDER == "openai":
        from langchain_openai import ChatOpenAI
        return ChatOpenAI(model=config.LLM_MODEL, temperature=temperature)
    from langchain_ollama import ChatOllama
    return ChatOllama(model=config.LLM_MODEL, temperature=temperature, keep_alive=config.OLLAMA_KEEP_ALIVE,
                      num_ctx=config.OLLAMA_NUM_CTX, num_predict=config.OLLAMA_NUM_PREDICT)


def json_mode(llm, schema: dict | None = PLAN_SCHEMA):
    """The same model, told to answer in JSON (Ollama: constrained to `schema`). Any other object,
    such as a stand-in model in a test, is returned unchanged."""
    name = type(llm).__name__
    if name == "ChatOllama":
        return llm.bind(format=schema or "json")
    if name == "ChatOpenAI":
        return llm.bind(response_format={"type": "json_object"})
    return llm


def parse_plan(text: str) -> tuple[dict, str | None]:
    """Turn the model's reply into {"recipes": [...]}. Returns (plan, error); error is None when a
    non-empty recipe list was found, otherwise a short reason that is fed back to the model."""
    text = re.sub(r"```(?:json)?", "", text or "")
    data = None
    for cand in (text, *(m.group(0) for m in [re.search(r"\{.*\}", text, re.S), re.search(r"\[.*\]", text, re.S)] if m)):
        try:
            data = json.loads(cand); break
        except (json.JSONDecodeError, TypeError):
            continue
    if data is None:
        return {"recipes": []}, "reply was not valid JSON"
    if isinstance(data, list):                       # a bare list of recipes
        data = {"recipes": data}
    if isinstance(data, dict) and "recipes" not in data:
        key = next((k for k in data if k.lower().startswith("recipe")), None)
        if key is not None:                          # "Recipes", "recipe", ...
            data = {"recipes": data[key]}
        elif "title" in data:                        # one recipe on its own
            data = {"recipes": [data]}
    recipes = data.get("recipes") if isinstance(data, dict) else None
    if isinstance(recipes, dict):
        recipes = [recipes]
    if not isinstance(recipes, list):
        return {"recipes": []}, 'reply had no "recipes" list'
    recipes = [r for r in recipes if isinstance(r, dict)]
    for r in recipes:                                # a string where a list belongs -> one-item list
        for k in ("uses_urgent", "ingredients", "steps"):
            if isinstance(r.get(k), str):
                r[k] = [r[k]]
    if not recipes:
        return {"recipes": []}, "reply contained no recipes"
    return {"recipes": recipes}, None


def token_usage(msg) -> int:
    """Best-effort token count from a LangChain AIMessage (0 if the provider gives none)."""
    meta = getattr(msg, "usage_metadata", None) or {}
    return int(meta.get("total_tokens", 0))
