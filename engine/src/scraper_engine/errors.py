"""Exceções do engine."""


class EngineError(Exception):
    """Base das exceções do engine."""


class SpecError(EngineError, ValueError):
    """Spec inválida (YAML malformado, campo desconhecido, tipo errado, etc.)."""


class ExtractionError(EngineError):
    """O extrator não encontrou o marcador ou o array de itens esperado na página."""


class NormalizationError(EngineError, ValueError):
    """Um valor não pôde ser normalizado; é contado por campo, não derruba a run."""


class VerticalError(EngineError):
    """Vertical não instalada, registrada mais de uma vez ou com registro inválido."""
