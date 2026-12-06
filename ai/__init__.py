"""Potok AI: wstępne czyszczenie transkrypcji, LLM czyszczący, przekazanie do basal-omni.

Wejście: cała rozmowa zgłoszenia (repo.get_llm_input), fragmenty na żywo (incident_id, seq, text) albo SMS.
Wyjście: PipelineResult (ai/schemas.py). Nic tu nie zapisuje do backendu.
"""
