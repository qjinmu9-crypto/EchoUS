"""ARPAbet -> Teaching Display IPA & Model Phoneme Vocabulary Symbol Maps.

Separates:
  1. ARPABET_TO_IPA_DISPLAY: Clean American English teaching IPA (preserves ʌ vs ə, ɔ, ʒ, ɾ, ʔ)
     so learners never see reduced TIMIT symbols like /mɛʃɝ/ for "measure" or /kəp/ for "cup".
  2. Model-specific SymbolMaps (eng2102, wav2vec2-xls-r-300m-timit) used strictly for alignment & GOP.
"""

from __future__ import annotations

from dataclasses import dataclass

Realization = tuple[str, ...]

# Dedicated teaching IPA display table (General American English)
ARPABET_TO_IPA_DISPLAY: dict[str, str] = {
    "AA": "ɑ",
    "AE": "æ",
    "AH": "ʌ",     # stressed strut (cup -> /kʌp/)
    "AX": "ə",     # unstressed schwa (about -> /əbaʊt/)
    "AO": "ɔ",
    "AW": "aʊ",
    "AY": "aɪ",
    "EH": "ɛ",
    "ER": "ɝ",
    "EY": "eɪ",
    "IH": "ɪ",
    "IY": "i",
    "OW": "oʊ",
    "OY": "ɔɪ",
    "UH": "ʊ",
    "UW": "u",
    "P": "p",
    "B": "b",
    "T": "t",
    "T_FLAP": "ɾ",
    "T_GLOTTAL": "ʔ",
    "D": "d",
    "D_FLAP": "ɾ",
    "K": "k",
    "G": "ɡ",
    "CH": "tʃ",
    "JH": "dʒ",
    "F": "f",
    "V": "v",
    "TH": "θ",
    "DH": "ð",
    "S": "s",
    "Z": "z",
    "SH": "ʃ",
    "ZH": "ʒ",     # measure -> /mɛʒɝ/
    "HH": "h",
    "M": "m",
    "N": "n",
    "NG": "ŋ",
    "L": "l",
    "R": "ɹ",
    "W": "w",
    "Y": "j",
}


def format_teaching_ipa(phones: tuple[str, ...] | list[str]) -> str:
    return "".join(ARPABET_TO_IPA_DISPLAY.get(p, p.lower()) for p in phones)


@dataclass(frozen=True)
class FlapTPolicy:
    accept_full_t: bool = True


class SymbolMap:
    def __init__(
        self,
        model_name: str,
        mapping: dict[str, list[Realization]],
        flap_realizations: set[Realization],
        full_t_realizations: set[Realization],
        d_flap_realizations: set[Realization] | None = None,
        glottal_t_realizations: set[Realization] | None = None,
    ) -> None:
        self.model_name = model_name
        self.mapping = mapping
        self.flap_realizations = flap_realizations
        self.full_t_realizations = full_t_realizations
        self.d_flap_realizations = d_flap_realizations or ({("d",)} | flap_realizations)
        self.glottal_t_realizations = glottal_t_realizations or {("t",), ("d",), ()}

    def acceptable_for(
        self,
        arpa_phone: str,
        flap_policy: FlapTPolicy | None = None,
    ) -> list[Realization]:
        if arpa_phone == "T_FLAP":
            policy = flap_policy or FlapTPolicy(accept_full_t=True)
            reals = list(self.flap_realizations)
            if policy.accept_full_t:
                reals.extend(self.full_t_realizations)
            return reals
        if arpa_phone == "D_FLAP":
            return list(self.d_flap_realizations)
        if arpa_phone == "T_GLOTTAL":
            return list(self.glottal_t_realizations)
        return self.mapping.get(arpa_phone, [(arpa_phone.lower(),)])

    def canonical_display(self, arpa_phone: str) -> str:
        return ARPABET_TO_IPA_DISPLAY.get(arpa_phone, arpa_phone.lower())

    def primary_model_token(self, arpa_phone: str) -> str | None:
        """Primary single model vocab token for CTC forced alignment / GOP."""
        reals = self.acceptable_for(arpa_phone)
        for r in reals:
            if len(r) == 1:
                return r[0]
        return None

    def classify_flap_match(self, matched: Realization) -> str | None:
        if matched in self.flap_realizations:
            return "flap_t"
        if matched in self.full_t_realizations:
            return "full_t"
        return None


ENG2102_MAPPING: dict[str, list[Realization]] = {
    "AA": [("ɑ",), ("a",), ("ɔ",)],
    "AE": [("æ",)],
    "AH": [("ʌ",), ("ə",)],                 # stressed strut (no 'a' / 'ɑ'!)
    "AX": [("ə",), ("ʌ",), ("ɪ",)],         # unstressed schwa
    "AO": [("ɔ",), ("ɑ",)],
    "EH": [("ɛ",), ("e",)],
    "ER": [("ɹ̩",), ("ə", "ɹ"), ("ʌ", "ɹ"), ("ɛ", "ɹ")],
    "IH": [("ɪ",), ("ə",)],
    "IY": [("i",), ("i", "j")],
    "UH": [("ʊ",)],
    "UW": [("u",), ("u", "w")],
    "AY": [("a", "j"), ("ɑ", "j"), ("a", "ɪ"), ("ɑ", "ɪ"), ("a", "i")],
    "AW": [("a", "w"), ("ɑ", "w"), ("æ", "w"), ("a", "ʊ"), ("ɑ", "ʊ")],
    "OY": [("ɔ", "j"), ("o", "j"), ("ɔ", "ɪ"), ("o", "ɪ")],
    "EY": [("e", "j"), ("ɛ", "j"), ("e", "ɪ"), ("e",)],
    "OW": [("o", "w"), ("o", "ʊ"), ("o",)],
    "P": [("p",)], "B": [("b",)], "T": [("t",)], "D": [("d",)], "K": [("k",)], "G": [("ɡ",)],
    "CH": [("t͡ʃ",), ("t", "ʃ")], "JH": [("d͡ʒ",), ("d", "ʒ")],
    "F": [("f",)], "V": [("v",)], "TH": [("θ",)], "DH": [("ð",)],
    "S": [("s",)], "Z": [("z",)], "SH": [("ʃ",)], "ZH": [("ʒ",)], "HH": [("h",)],
    "M": [("m",)], "N": [("n",)], "NG": [("ŋ",), ("n", "ɡ")],
    "L": [("l",)], "R": [("ɹ",), ("ɹ̩",)], "W": [("w",)], "Y": [("j",)],
}

ENG2102_SYMBOL_MAP = SymbolMap(
    model_name="eng2102",
    mapping=ENG2102_MAPPING,
    flap_realizations={("d",)},
    full_t_realizations={("t",)},
    d_flap_realizations={("d",)},
    glottal_t_realizations={("t",), ("d",), ()},
)

# vitouphy/wav2vec2-xls-r-300m-timit-phoneme (42-token American English IPA)
# Tightened per review: stressed AH no longer accepts 'ɑ' (so cup != cop!).
WAV2VEC2_TIMIT_MAPPING: dict[str, list[Realization]] = {
    "AA": [("ɑ",)],
    "AE": [("æ",)],
    "AH": [("ə",)],                         # TIMIT merges ʌ -> ə; strict against ɑ (cup != cop)
    "AX": [("ə",), ("ɪ",)],                 # unstressed schwa / TIMIT ix -> ɪ
    "AO": [("ɑ",), ("oʊ",)],
    "EH": [("ɛ",)],
    "ER": [("ɝ",), ("ə", "ɹ")],
    "IH": [("ɪ",), ("ə",)],
    "IY": [("i",)],
    "UH": [("ʊ",)],
    "UW": [("u",)],
    "AY": [("aɪ",), ("ɑ", "ɪ")],
    "AW": [("aʊ",), ("ɑ", "ʊ")],
    "OY": [("ɔɪ",), ("oʊ", "ɪ")],
    "EY": [("eɪ",), ("ɛ", "ɪ")],
    "OW": [("oʊ",)],
    "P": [("p",)], "B": [("b",)], "T": [("t",)], "D": [("d",)], "K": [("k",)], "G": [("g",)],
    "CH": [("ʧ",), ("t", "ʃ")], "JH": [("ʤ",), ("d", "ʃ")],
    "F": [("f",)], "V": [("v",)], "TH": [("θ",)], "DH": [("ð",)],
    "S": [("s",)], "Z": [("z",)], "SH": [("ʃ",)], "ZH": [("ʃ",), ("ʤ",)], "HH": [("h",)],
    "M": [("m",)], "N": [("n",)], "NG": [("ŋ",), ("n", "g")],
    "L": [("l",)], "R": [("ɹ",), ("ɝ",)], "W": [("w",)], "Y": [("j",)],
}

WAV2VEC2_TIMIT_SYMBOL_MAP = SymbolMap(
    model_name="wav2vec2-xls-r-300m-timit",
    mapping=WAV2VEC2_TIMIT_MAPPING,
    flap_realizations={("ɾ",)},
    full_t_realizations={("t",)},
    d_flap_realizations={("d",), ("ɾ",)},
    glottal_t_realizations={("t",), ("d",), ("ɾ",), ()},
)
