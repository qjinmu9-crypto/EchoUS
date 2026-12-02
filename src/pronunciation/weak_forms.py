"""Fixed American English function-word weak-form dictionary.

Uses `AX` for unstressed schwa (/ə/) and `AH` for stressed strut (/ʌ/) so
strong vs weak vowels stay cleanly separated. Overlapping strong/weak forms
are marked `neutral` in g2p rather than falsely praised as weak.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class FunctionWordForms:
    word: str
    strong: tuple[tuple[str, ...], ...]
    weak: tuple[tuple[str, ...], ...]
    h_drop_weak: tuple[tuple[str, ...], ...] = ()  # only valid non-phrase-initially


WEAK_FORM_TABLE: dict[str, FunctionWordForms] = {
    # Prepositions
    "to": FunctionWordForms("to", strong=(("T", "UW"),), weak=(("T", "AX"), ("T", "UH"))),
    "of": FunctionWordForms("of", strong=(("AH", "V"), ("AA", "V")), weak=(("AX", "V"), ("AX",))),
    "for": FunctionWordForms("for", strong=(("F", "AO", "R"),), weak=(("F", "ER"),)),
    "at": FunctionWordForms("at", strong=(("AE", "T"),), weak=(("AX", "T"),)),
    "from": FunctionWordForms("from", strong=(("F", "R", "AH", "M"), ("F", "R", "AA", "M")), weak=(("F", "R", "AX", "M"), ("F", "ER", "M"))),
    # Articles & determiners
    "a": FunctionWordForms("a", strong=(("EY",),), weak=(("AX",),)),
    "an": FunctionWordForms("an", strong=(("AE", "N"),), weak=(("AX", "N"),)),
    "the": FunctionWordForms("the", strong=(("DH", "IY"),), weak=(("DH", "AX"), ("DH", "IH"))),
    "some": FunctionWordForms("some", strong=(("S", "AH", "M"),), weak=(("S", "AX", "M"), ("S", "M"))),
    "that": FunctionWordForms("that", strong=(("DH", "AE", "T"),), weak=(("DH", "AX", "T"),)),
    # Conjunctions
    "and": FunctionWordForms("and", strong=(("AE", "N", "D"),), weak=(("AX", "N", "D"), ("AX", "N"), ("N",))),
    "but": FunctionWordForms("but", strong=(("B", "AH", "T"),), weak=(("B", "AX", "T"),)),
    "or": FunctionWordForms("or", strong=(("AO", "R"),), weak=(("ER",),)),
    "as": FunctionWordForms("as", strong=(("AE", "Z"),), weak=(("AX", "Z"),)),
    "than": FunctionWordForms("than", strong=(("DH", "AE", "N"),), weak=(("DH", "AX", "N"),)),
    # Auxiliary & modal verbs
    "can": FunctionWordForms("can", strong=(("K", "AE", "N"),), weak=(("K", "AX", "N"), ("K", "N"))),
    "was": FunctionWordForms("was", strong=(("W", "AA", "Z"), ("W", "AH", "Z")), weak=(("W", "AX", "Z"),)),
    "were": FunctionWordForms("were", strong=(("W", "ER"),), weak=(("W", "ER"),)),
    "am": FunctionWordForms("am", strong=(("AE", "M"),), weak=(("AX", "M"), ("M",))),
    "are": FunctionWordForms("are", strong=(("AA", "R"),), weak=(("ER",),)),
    "is": FunctionWordForms("is", strong=(("IH", "Z"),), weak=(("AX", "Z"), ("Z",), ("S",))),
    "be": FunctionWordForms("be", strong=(("B", "IY"),), weak=(("B", "IH"),)),
    "been": FunctionWordForms("been", strong=(("B", "IH", "N"), ("B", "IY", "N")), weak=(("B", "AX", "N"),)),
    "do": FunctionWordForms("do", strong=(("D", "UW"),), weak=(("D", "AX"), ("D", "UH"))),
    "does": FunctionWordForms("does", strong=(("D", "AH", "Z"),), weak=(("D", "AX", "Z"),)),
    "have": FunctionWordForms("have", strong=(("HH", "AE", "V"),), weak=(("HH", "AX", "V"),), h_drop_weak=(("AX", "V"), ("V",))),
    "has": FunctionWordForms("has", strong=(("HH", "AE", "Z"),), weak=(("HH", "AX", "Z"),), h_drop_weak=(("AX", "Z"), ("Z",))),
    "had": FunctionWordForms("had", strong=(("HH", "AE", "D"),), weak=(("HH", "AX", "D"),), h_drop_weak=(("AX", "D"), ("D",))),
    "would": FunctionWordForms("would", strong=(("W", "UH", "D"),), weak=(("W", "AX", "D"), ("AX", "D"), ("D",))),
    "could": FunctionWordForms("could", strong=(("K", "UH", "D"),), weak=(("K", "AX", "D"),)),
    "should": FunctionWordForms("should", strong=(("SH", "UH", "D"),), weak=(("SH", "AX", "D"),)),
    "must": FunctionWordForms("must", strong=(("M", "AH", "S", "T"),), weak=(("M", "AX", "S", "T"), ("M", "AX", "S"))),
    "shall": FunctionWordForms("shall", strong=(("SH", "AE", "L"),), weak=(("SH", "AX", "L"),)),
    "will": FunctionWordForms("will", strong=(("W", "IH", "L"),), weak=(("W", "AX", "L"), ("AX", "L"), ("L",))),
    # Pronouns & existential
    "you": FunctionWordForms("you", strong=(("Y", "UW"),), weak=(("Y", "AX"), ("Y", "UH"))),
    "your": FunctionWordForms("your", strong=(("Y", "AO", "R"), ("Y", "UH", "R")), weak=(("Y", "ER"),)),
    "he": FunctionWordForms("he", strong=(("HH", "IY"),), weak=(("HH", "IH"),), h_drop_weak=(("IY",), ("IH",))),
    "him": FunctionWordForms("him", strong=(("HH", "IH", "M"),), weak=(("HH", "AX", "M"),), h_drop_weak=(("IH", "M"), ("AX", "M"))),
    "his": FunctionWordForms("his", strong=(("HH", "IH", "Z"),), weak=(("HH", "AX", "Z"),), h_drop_weak=(("IH", "Z"),)),
    "her": FunctionWordForms("her", strong=(("HH", "ER"),), weak=(("HH", "ER"),), h_drop_weak=(("ER",),)),
    "she": FunctionWordForms("she", strong=(("SH", "IY"),), weak=(("SH", "IH"),)),
    "we": FunctionWordForms("we", strong=(("W", "IY"),), weak=(("W", "IH"),)),
    "us": FunctionWordForms("us", strong=(("AH", "S"),), weak=(("AX", "S"),)),
    "them": FunctionWordForms("them", strong=(("DH", "EH", "M"),), weak=(("DH", "AX", "M"), ("AX", "M"))),
    "there": FunctionWordForms("there", strong=(("DH", "EH", "R"),), weak=(("DH", "ER"),)),
}


def get_function_word_forms(word: str) -> FunctionWordForms | None:
    return WEAK_FORM_TABLE.get(word.lower())
