"""Re-ranking: a small free model reads the question and each piece together.

Search is fast but rough. This model is slower but reads better, so it only
puts the pieces that search already found in a better order.
"""

import numpy as np
import onnxruntime
from huggingface_hub import hf_hub_download
from tokenizers import Tokenizer

from energy.documents import DATA_DIR

MODEL = "Xenova/ms-marco-MiniLM-L-6-v2"
# This exact version, so the results stay the same on every computer.
REVISION = "a09144355adeed5f58c8ed011d209bf8ee5a1fec"
MAX_TOKENS = 512
BATCH = 16


def get_file(name: str) -> str:
    """Download a model file the first time. After that, use the saved copy."""
    folder = DATA_DIR / "models" / "reranker"
    return hf_hub_download(MODEL, name, revision=REVISION, local_dir=folder)


class Reranker:
    def __init__(self):
        self.tokenizer = Tokenizer.from_file(get_file("tokenizer.json"))
        # If a text is too long, cut the piece and never the question.
        self.tokenizer.enable_truncation(MAX_TOKENS, strategy="only_second")
        self.tokenizer.enable_padding()
        self.model = onnxruntime.InferenceSession(
            get_file("onnx/model_quantized.onnx"), providers=["CPUExecutionProvider"]
        )

    def score(self, question: str, texts: list[str]) -> list[float]:
        """Return one score for each text. Higher means a better match."""
        # A very long question would leave no room for the piece.
        question = " ".join(question.split()[:100])
        # Texts of similar length go together, which saves time.
        order = sorted(range(len(texts)), key=lambda i: len(texts[i]))
        scores = [0.0] * len(texts)
        for start in range(0, len(order), BATCH):
            batch = order[start : start + BATCH]
            encoded = self.tokenizer.encode_batch([(question, texts[i]) for i in batch])
            output = self.model.run(
                None,
                {
                    "input_ids": np.array([e.ids for e in encoded], dtype=np.int64),
                    "attention_mask": np.array(
                        [e.attention_mask for e in encoded], dtype=np.int64
                    ),
                    "token_type_ids": np.array([e.type_ids for e in encoded], dtype=np.int64),
                },
            )[0]
            for i, value in zip(batch, output[:, 0]):
                scores[i] = float(value)
        return scores
