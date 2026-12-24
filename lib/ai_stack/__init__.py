"""Opt-in AI stage adapters. Each adapter is off unless its env var selects it, and every one
falls back to the current tool (returns None) on any failure, so the pipeline never breaks."""
