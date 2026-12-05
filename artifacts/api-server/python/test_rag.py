"""اختبارات تكامل للاسترجاع المحلي الفعلي عبر FastEmbed وFAISS.

تتحقق من أن أسئلة مجالين مختلفين تصل إلى مراجعها المؤلفة، لا إلى نتائج فارغة
أو فهرس شكلي؛ لذا تتطلب توافر النموذج المحلي وإمكانية إنشاء الفهرس.
"""

import unittest

from rag import retrieve


class LocalVectorRetrievalTests(unittest.TestCase):
    """تثبت أن البحث الدلالي يميز مراجع المخاطر والمنهجيات."""

    def test_risk_register_retrieval_uses_risk_reference(self) -> None:
        """يتأكد من إرجاع مرجع فئة المخاطر عند السؤال عن سجل المخاطر."""
        try:
            results = retrieve(
                "How should I record likelihood, impact, owner, mitigation, trigger, and contingency in a risk register?",
                limit=5,
            )
        except Exception as exc:
            self.fail(
                "Local FastEmbed/FAISS risk retrieval failed. Check model download access, ONNX runtime, "
                f"and local index permissions. Original error: {type(exc).__name__}: {exc}"
            )
        self.assertTrue(results, "FAISS returned no results for a risk-register question.")
        self.assertTrue(
            any(doc.metadata.get("category") == "Risk" for doc in results),
            "The local vector search did not retrieve the authored risk-register reference.",
        )

    def test_methodology_selection_retrieval_uses_methodology_reference(self) -> None:
        """يتأكد من إرجاع مرجع المنهجيات عند مقارنة أساليب التسليم."""
        try:
            results = retrieve(
                "Compare predictive Waterfall with adaptive Agile and Scrum when requirements are uncertain "
                "and stakeholders can review increments.",
                limit=5,
            )
        except Exception as exc:
            self.fail(
                "Local FastEmbed/FAISS methodology retrieval failed. Check model download access, ONNX runtime, "
                f"and local index permissions. Original error: {type(exc).__name__}: {exc}"
            )
        self.assertTrue(results, "FAISS returned no results for a methodology-selection question.")
        self.assertTrue(
            any(doc.metadata.get("category") == "Methodology" for doc in results),
            "The local vector search did not retrieve the authored methodology-selection reference.",
        )


if __name__ == "__main__":
    unittest.main()