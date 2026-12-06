"""Potok AI: wstępne czyszczenie transkrypcji, LLM czyszczący, przekazanie do basal-omni.

Wejście: fragmenty z Whispera (call_id, seq, text) albo SMS obywatela.
Wyjście: PipelineResult (ai/schemas.py). Nic tu nie zapisuje do backendu.
"""
