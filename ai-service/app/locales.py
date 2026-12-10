RESPONSE_LANGUAGE_NAMES = {
    "en": "English",
    "as": "Assamese",
    "bn": "Bengali",
    "brx": "Bodo",
    "doi": "Dogri",
    "gu": "Gujarati",
    "hi": "Hindi",
    "kn": "Kannada",
    "ks": "Kashmiri",
    "kok": "Konkani",
    "mai": "Maithili",
    "ml": "Malayalam",
    "mni": "Manipuri (Meitei)",
    "mr": "Marathi",
    "ne": "Nepali",
    "or": "Odia",
    "pa": "Punjabi",
    "sa": "Sanskrit",
    "sat": "Santali",
    "sd": "Sindhi",
    "ta": "Tamil",
    "te": "Telugu",
    "ur": "Urdu",
}


def response_language_instruction(language: str) -> str:
    name = RESPONSE_LANGUAGE_NAMES[language]
    return (
        f"Write all user-facing narrative fields in {name}. Preserve evidence excerpts, "
        "customer quotations, source names, record IDs, and numeric values in their original form. "
        "Keep JSON keys and enum values exactly as required by the schema."
    )
