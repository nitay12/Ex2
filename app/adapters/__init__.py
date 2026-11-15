"""Adapters for the LLM and the transcription service.

Both sit behind small interfaces so they can be swapped (provider chosen after
a real Hebrew test) and faked in tests. Every method raises ``AdapterError`` on
failure; callers own the fallback behaviour.
"""
