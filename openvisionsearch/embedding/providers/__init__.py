"""Embedding provider implementations package."""

from openvisionsearch.embedding.providers.onnx_provider import ONNXProvider
from openvisionsearch.embedding.providers.openclip_provider import OpenCLIPProvider

__all__ = ["ONNXProvider", "OpenCLIPProvider"]
