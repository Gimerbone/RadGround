"""MedGemma: one picture, one question and the numbered boxes in, the text of an answer out."""

from __future__ import annotations

import json
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas  # noqa: F401  (must be imported before torch on Windows)
import torch
from PIL import Image
from transformers import (
    AutoModelForImageTextToText,
    AutoProcessor,
    BitsAndBytesConfig,
    StoppingCriteria,
)
from transformers.utils.logging import disable_progress_bar

from cxr.contracts import DetectorOutput, Finding, VlmAnswer, free_answer_ended
from cxr.data.dicom import LONGEST, resize_longest
from cxr.geometry import pad_to_square
from cxr.vlm.prompt import before_echo, beginning, echoes, free_messages, messages

MAX_NEW_TOKENS = 320
MAX_FREE_TOKENS = 220  # three long sentences


@dataclass(frozen=True)
class Vlm:
    model: torch.nn.Module
    processor: object


def in_4_bit() -> BitsAndBytesConfig:
    """The same rounding as planned for the training (HANDOFF.md, phase 4)."""
    return BitsAndBytesConfig(
        load_in_4bit=True,
        bnb_4bit_quant_type="nf4",
        bnb_4bit_compute_dtype=torch.bfloat16,
        bnb_4bit_use_double_quant=True,
    )


def load(folder: Path, adapter: Path | None = None, device: str = "cuda", **more) -> Vlm:
    """From disk only. ``adapter``: what a training with LoRA wrote, on top of ``folder``."""
    disable_progress_bar()  # it would fill the service's log
    model = AutoModelForImageTextToText.from_pretrained(
        folder,
        dtype=torch.bfloat16,
        device_map={"": device},
        local_files_only=True,
        use_kernels=False,
        **more,
    )
    if adapter:
        # Not with local_files_only: transformers 5.27.1 fails on it. A test checks that this
        # stays away from the internet.
        model.load_adapter(str(adapter))
    return Vlm(model.eval(), AutoProcessor.from_pretrained(folder, local_files_only=True))


def prepared(pixels: np.ndarray) -> Image.Image:
    """The picture as training gets it: the stored size, padded to a square like the boxes."""
    return Image.fromarray(pad_to_square(resize_longest(pixels, LONGEST))).convert("RGB")


def up_to_its_end(text: str) -> str | None:
    """The JSON object that ``text`` begins with, or ``None`` while it is not complete."""
    try:
        return text[: json.JSONDecoder().raw_decode(text)[1]]
    except (json.JSONDecodeError, RecursionError):
        return None


class WhenComplete(StoppingCriteria):
    """The untrained MedGemma often writes its whole answer again after the first. That took
    seconds, and made the answer invalid, so that it was asked a second time."""

    def __init__(self, text_of: Callable[[torch.Tensor], str], complete: Callable[[str], bool]):
        self.text_of, self.complete = text_of, complete

    def __call__(self, input_ids: torch.Tensor, scores: torch.Tensor, **_) -> torch.Tensor:
        done = [self.complete(self.text_of(ids)) for ids in input_ids]
        return torch.tensor(done, device=input_ids.device)


def _inputs(vlm: Vlm, conversation: list[dict]):
    return vlm.processor.apply_chat_template(
        conversation,
        add_generation_prompt=True,
        tokenize=True,
        return_dict=True,
        return_tensors="pt",
    ).to(vlm.model.device, dtype=torch.bfloat16)


def _how(attempt: int) -> dict:
    """The first attempt always gives the same text. A second one is drawn at random, because the
    same text again would be just as invalid."""
    torch.manual_seed(attempt)
    return (
        {"do_sample": True, "temperature": 0.7, "top_p": 0.95} if attempt else {"do_sample": False}
    )


@torch.inference_mode()
def answer(
    vlm: Vlm,
    pixels: np.ndarray,
    question: str,
    found: DetectorOutput | None,
    attempt: int = 0,
    decided: VlmAnswer | None = None,
) -> str:
    """The whole answer as text. With ``decided`` the model only writes the reason."""
    asked_for = messages(prepared(pixels), question, found, decided is not None)
    inputs = _inputs(vlm, asked_for)
    start = vlm.processor.tokenizer(
        beginning(decided), add_special_tokens=False, return_tensors="pt"
    )
    start = start["input_ids"].to(vlm.model.device)
    asked = inputs["input_ids"].shape[1]
    for name in ("input_ids", "attention_mask", "token_type_ids"):
        more = {"input_ids": start, "attention_mask": torch.ones_like(start)}
        more = more.get(name, torch.zeros_like(start))
        inputs[name] = torch.cat([inputs[name], more], dim=1)

    def text_of(ids: torch.Tensor) -> str:
        return vlm.processor.decode(ids[asked:], skip_special_tokens=True)

    stop = [WhenComplete(text_of, lambda text: up_to_its_end(text) is not None)]
    out = vlm.model.generate(
        **inputs, max_new_tokens=MAX_NEW_TOKENS, stopping_criteria=stop, **_how(attempt)
    )
    text = text_of(out[0])
    return up_to_its_end(text) or text


@torch.inference_mode()
def talk(
    vlm: Vlm,
    pixels: np.ndarray,
    question: str,
    found: DetectorOutput,
    attempt: int = 0,
    about: Sequence[Finding] = (),
) -> str:
    """A free answer in plain sentences, for questions that the boxes cannot answer, or about
    boxes that the doctor points to."""
    inputs = _inputs(vlm, free_messages(prepared(pixels), question, found, about))
    asked = inputs["input_ids"].shape[1]

    def text_of(ids: torch.Tensor) -> str:
        return vlm.processor.decode(ids[asked:], skip_special_tokens=True)

    def ended(text: str) -> bool:
        return free_answer_ended(text) or echoes(text)

    stop = [WhenComplete(text_of, ended)]
    out = vlm.model.generate(
        **inputs, max_new_tokens=MAX_FREE_TOKENS, stopping_criteria=stop, **_how(attempt)
    )
    return before_echo(text_of(out[0]))
