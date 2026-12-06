"""Ustawienia potoku. Wszystko można nadpisać zmiennymi środowiskowymi."""
import os

OLLAMA_HOST = os.getenv("OLLAMA_HOST", "http://localhost:11434")
# Ten sam model obsługuje agenta (inny prompt), więc nazwa jest wspólna.
CLEANER_MODEL = os.getenv("CLEANER_MODEL", "qwen3:4b")
# Długi keep_alive, żeby model nie był zwalniany w trakcie demo (PDF, „Modele i pamięć”).
KEEP_ALIVE = os.getenv("OLLAMA_KEEP_ALIVE", "2h")
NUM_CTX = int(os.getenv("CLEANER_NUM_CTX", "4096"))
NUM_PREDICT = int(os.getenv("CLEANER_NUM_PREDICT", "768"))
TEMPERATURE = float(os.getenv("CLEANER_TEMPERATURE", "0"))
SEED = int(os.getenv("CLEANER_SEED", "42"))
# Druga próba, gdy model zwróci niepoprawny JSON; potem zostaje poprzedni stan.
MAX_ATTEMPTS = int(os.getenv("CLEANER_MAX_ATTEMPTS", "2"))
SUMMARY_MAX_CHARS = 240
# Dłuższy „adres” to przepisane zdanie, nie adres („Aleje Jerozolimskie 54 m. 3” ma 5 słów).
ADDRESS_MAX_WORDS = 6
# Ile słów cytatu musi wystąpić w transkrypcji, żeby uznać go za prawdziwy.
QUOTE_MIN_COVERAGE = 0.75
