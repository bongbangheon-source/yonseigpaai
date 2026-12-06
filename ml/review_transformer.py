"""Local, offline encoder training with masked topic and attribute losses."""

import json
import os
from collections import Counter
from pathlib import Path
from random import Random
from shutil import copyfile
from tempfile import NamedTemporaryFile, TemporaryDirectory

import torch
from safetensors.torch import load_file, save_file
from torch import nn
from torch.nn import functional as F
from transformers import (
    AutoConfig,
    AutoModel,
    AutoTokenizer,
    BertConfig,
    PreTrainedTokenizerFast,
    RobertaConfig,
)

from ml.review_training_data import HEADS, LEAVES

FAMILIES = {"kobert": ("bert", "skt/kobert-base-v1"), "klue-roberta": ("roberta", "klue/roberta-base")}


def load_review_tokenizer(folder):
    folder = Path(folder)
    files = ("config.json", "tokenizer_config.json", "special_tokens_map.json", "spiece.model")
    offline = {"local_files_only": True, "trust_remote_code": False}
    needs_ascii = (os.name == "nt" and not str(folder.resolve()).isascii()
                   and (folder / "spiece.model").is_file() and not (folder / "tokenizer.json").is_file())
    if not needs_ascii:
        return AutoTokenizer.from_pretrained(folder, **offline)
    # SentencePiece's Windows filename API cannot read this Unicode path.
    with TemporaryDirectory(prefix="review-tokenizer-") as scratch:
        for name in files:
            if (folder / name).is_file():
                copyfile(folder / name, Path(scratch) / name)
        tokenizer = AutoTokenizer.from_pretrained(scratch, **offline)
        if not tokenizer.is_fast:
            raise ValueError("fast_sentencepiece_conversion_required")
        return tokenizer


def tiny_tokenizer(rows):
    from tokenizers import Tokenizer
    from tokenizers.models import WordPiece
    from tokenizers.pre_tokenizers import BertPreTokenizer
    from tokenizers.processors import TemplateProcessing

    special = ["[PAD]", "[UNK]", "[CLS]", "[SEP]", "[MASK]"]
    counts = Counter(char for row in rows for char in row.text if not char.isspace())
    symbols = sorted(counts, key=lambda char: (-counts[char], char))[:189]
    entries = [*special, *symbols, *(f"##{char}" for char in symbols)]
    vocab = {token: index for index, token in enumerate(entries)}
    tok = Tokenizer(WordPiece(vocab, unk_token="[UNK]"))
    tok.pre_tokenizer = BertPreTokenizer()
    tok.post_processor = TemplateProcessing(single="[CLS] $A [SEP]",
                                            special_tokens=[("[CLS]", 2), ("[SEP]", 3)])
    return PreTrainedTokenizerFast(tokenizer_object=tok, pad_token="[PAD]", unk_token="[UNK]",
                                   cls_token="[CLS]", sep_token="[SEP]", mask_token="[MASK]")


class EncoderClassifier(nn.Module):
    def __init__(self, encoder, names, cls_token_id):
        super().__init__()
        if cls_token_id is None:
            raise ValueError("classifier_token_required")
        self.encoder = encoder
        self.cls_token_id = cls_token_id
        self.names = tuple(names)
        self.layers = nn.ModuleList(nn.Linear(encoder.config.hidden_size, 1 if name in LEAVES else len(HEADS[name]))
                                    for name in self.names)

    def forward(self, *, special_tokens_mask, **tokens):
        hidden = self.encoder(**tokens).last_hidden_state
        classifier_token = tokens["input_ids"].eq(self.cls_token_id) & special_tokens_mask.bool()
        positions = classifier_token.long().argmax(dim=1)
        pooled = hidden[torch.arange(hidden.shape[0], device=hidden.device), positions]
        return {name: head(pooled) for name, head in zip(self.names, self.layers, strict=True)}


def masked_loss(logits, annotations, weights):
    losses = []
    for key, value in logits.items():
        known = [(i, row[key]) for i, row in enumerate(annotations) if key in row]
        if not known:
            continue
        indices, labels = zip(*known, strict=True)
        labels = torch.tensor(labels, device=value.device)
        if key in LEAVES:
            losses.append(F.binary_cross_entropy_with_logits(value[list(indices), 0], labels.float(),
                                                              weight=weights[key][labels]))
        else:
            losses.append(F.cross_entropy(value[list(indices)], labels, weight=weights[key]))
    return torch.stack(losses).mean() if losses else None


class TransformerReviewModel:
    def __init__(self, network, tokenizer, family, length, *, device="cpu", tiny=False):
        self.network = network.to(device)
        self.tokenizer = tokenizer
        self.family = family
        self.length = length
        self.device = device
        self.tiny = tiny

    @classmethod
    def create(cls, rows, family, length, device, encoder_dir=None):
        model_type, _ = FAMILIES[family]
        if encoder_dir:
            if not (Path(encoder_dir) / "model.safetensors").is_file():
                raise ValueError("safe_pretrained_weights_required")
            tokenizer = load_review_tokenizer(encoder_dir)
            model = AutoModel.from_pretrained(encoder_dir, local_files_only=True, trust_remote_code=False,
                                              use_safetensors=True)
            if model.config.model_type != model_type or length >= model.config.max_position_embeddings - 1:
                raise ValueError("incompatible_encoder")
        else:
            tokenizer = tiny_tokenizer(rows)
            config_type = BertConfig if model_type == "bert" else RobertaConfig
            config = config_type(vocab_size=len(tokenizer), hidden_size=24, num_attention_heads=4,
                                 num_hidden_layers=1, intermediate_size=48, max_position_embeddings=length + 4,
                                 pad_token_id=tokenizer.pad_token_id)
            model = AutoModel.from_config(config, trust_remote_code=False)
        labels = [row.targets() for row in rows]
        counts = {key: Counter(row[key] for row in labels if key in row) for key in HEADS}
        weights = {key: torch.tensor([min(4., sum(count.values()) / (len(count) * max(1, count[i])))
                                      for i in range(len(HEADS[key]))], device=device)
                   for key, count in counts.items() if len(count) >= 2}
        if not weights:
            raise ValueError("insufficient_training_support")
        return cls(EncoderClassifier(model, weights, tokenizer.cls_token_id), tokenizer, family, length, device=device,
                   tiny=not encoder_dir), weights

    def tokens(self, texts):
        return self.tokenizer(texts, padding=True, truncation=True, max_length=self.length,
                              return_special_tokens_mask=True, return_token_type_ids=False,
                              return_tensors="pt").to(self.device)

    def retained_ranges(self, texts):
        if not self.tokenizer.is_fast:
            return [None] * len(texts)
        ranges = self.tokenizer(texts, truncation=True, max_length=self.length,
                                return_offsets_mapping=True)["offset_mapping"]
        return [max((end for _, end in pairs), default=0) for pairs in ranges]

    def scores(self, texts):
        self.network.eval()
        with torch.inference_mode():
            raw = self.network(**self.tokens(texts))
            return {key: (torch.cat((1 - value.sigmoid(), value.sigmoid()), dim=1)
                          if key in LEAVES else value.softmax(dim=1)).cpu().numpy() for key, value in raw.items()}

    def save(self, folder):
        folder = Path(folder)
        self.network.encoder.config.save_pretrained(folder)
        self.tokenizer.save_pretrained(folder, legacy_format=False if self.tokenizer.is_fast else None)
        save_file({key: value.detach().cpu().contiguous() for key, value in self.network.state_dict().items()},
                  folder / "review.safetensors")
        (folder / "classifier.json").write_text(json.dumps({"family": self.family, "names": self.network.names,
                                                           "length": self.length, "tiny": self.tiny}), encoding="utf-8")

    @classmethod
    def load(cls, folder, device="cpu"):
        folder = Path(folder)
        meta = json.loads((folder / "classifier.json").read_text(encoding="utf-8"))
        config = AutoConfig.from_pretrained(folder, local_files_only=True, trust_remote_code=False)
        names = meta["names"]
        if config.model_type != FAMILIES[meta["family"]][0] or set(names) - HEADS.keys() or len(names) != len(set(names)):
            raise ValueError("invalid_model_heads")
        tokenizer = load_review_tokenizer(folder)
        network = EncoderClassifier(AutoModel.from_config(config, trust_remote_code=False), names, tokenizer.cls_token_id)
        network.load_state_dict(load_file(folder / "review.safetensors", device="cpu"), strict=True)
        return cls(network, tokenizer, meta["family"], meta["length"], device=device, tiny=meta["tiny"])


def save_epoch(checkpoint, state):
    with NamedTemporaryFile(dir=checkpoint.parent, suffix=".pt", delete=False) as stream:
        staged = Path(stream.name)
    try:
        torch.save(state, staged)
        staged.replace(checkpoint)
    finally:
        staged.unlink(missing_ok=True)


def train(model, weights, partitions, config, *, checkpoint=None, resume_epoch=False, signature=None):
    optimizer = torch.optim.AdamW(
        (value for value in model.network.parameters() if value.requires_grad),
        lr=config.learning_rate, weight_decay=config.weight_decay,
    )
    step, history, waiting, best = 0, [], 0, float("inf")
    if resume_epoch:
        saved = torch.load(checkpoint, map_location="cpu", weights_only=True)
        if saved["signature"] != signature or not 0 < len(saved["history"]) <= config.epochs:
            raise ValueError("checkpoint_input_changed")
        model.network.load_state_dict(saved["model"], strict=True)
        optimizer.load_state_dict(saved["optimizer"])
        torch.set_rng_state(saved["cpu_rng"])
        if model.device == "cuda":
            torch.cuda.set_rng_state_all(saved["cuda_rng"])
        step, history, waiting, best, best_state = (saved[key] for key in (
            "step", "history", "waiting", "best", "best_model",
        ))
    for epoch in range(len(history), config.epochs):
        if waiting >= config.patience:
            break
        order = list(partitions["train"])
        Random(config.seed + epoch).shuffle(order)
        model.network.train()
        if config.freeze_encoder:
            model.network.encoder.eval()
        optimizer.zero_grad(set_to_none=True)
        losses = []
        for n, i in enumerate(range(0, len(order), config.batch_size), 1):
            batch = order[i:i + config.batch_size]
            loss = masked_loss(model.network(**model.tokens([row.text for row in batch])),
                               [row.targets() for row in batch], weights)
            if loss is not None:
                (loss / config.accumulation).backward()
                losses.append(float(loss.detach()))
            if n % config.accumulation == 0 or i + config.batch_size >= len(order):
                step += 1
                for group in optimizer.param_groups:
                    group["lr"] = config.learning_rate * min(1, step / max(1, config.warmup))
                optimizer.step()
                optimizer.zero_grad(set_to_none=True)
        values = []
        model.network.eval()
        valid = partitions["validation"]
        with torch.inference_mode():
            for i in range(0, len(valid), config.batch_size):
                batch = valid[i:i + config.batch_size]
                loss = masked_loss(model.network(**model.tokens([row.text for row in batch])),
                                   [row.targets() for row in batch], weights)
                if loss is not None:
                    values.append(float(loss))
        if not losses or not values:
            raise ValueError("insufficient_masked_support")
        score = sum(values) / len(values)
        history.append({"epoch": epoch + 1, "training_loss": sum(losses) / len(losses), "validation_loss": score})
        if score < best:
            best, waiting = score, 0
            best_state = {key: value.detach().cpu().clone() for key, value in model.network.state_dict().items()}
        else:
            waiting += 1
        if checkpoint:
            save_epoch(checkpoint, {"signature": signature, "step": step, "history": history, "waiting": waiting,
                                    "best": best, "best_model": best_state, "model": model.network.state_dict(),
                                    "optimizer": optimizer.state_dict(), "cpu_rng": torch.get_rng_state(),
                                    "cuda_rng": torch.cuda.get_rng_state_all() if model.device == "cuda" else []})
    model.network.load_state_dict(best_state)
    return history
