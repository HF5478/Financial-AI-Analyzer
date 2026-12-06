"""Loughran-McDonald financial sentiment and tone analysis engine.

Per Section 3 (D13) and Task 18 of Financial AI Analyzer Design Document:
- Immutable ToneResult dataclass capturing positive, negative, and uncertainty word counts,
  net tone score ((pos - neg) / (pos + neg)), and uncertainty share (uncertainty / words).
- LMDictionary holding case-normalized uppercase word sets.
- Strict D13 invariant: standard financial accounting terms ('LIABILITY', 'LIABILITIES',
  'TAX', 'TAXES', 'DEBT', 'EXPENSE', 'CAPITAL') are NEVER treated as negative sentiment.
- Embedded standard Loughran-McDonald word lists for offline deterministic analysis.
- Custom dictionary loading support via load_lm_dictionary(path).
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
import json
from pathlib import Path
import re
from typing import Any

# Critical Invariant (§3 D13): Standard financial statement terms must never be negative
FORBIDDEN_NEGATIVE_TERMS: frozenset[str] = frozenset(
    {"LIABILITY", "LIABILITIES", "TAX", "TAXES", "DEBT", "EXPENSE", "CAPITAL"}
)

_WORD_REGEX = re.compile(r"\b[A-Za-z]+\b")


@dataclass(frozen=True)
class ToneResult:
    """Immutable tone analysis result for financial statement or 10-K text."""

    positive: int
    negative: int
    uncertainty: int
    words: int
    net_tone: float | None
    uncertainty_share: float | None

    def to_dict(self) -> dict[str, Any]:
        """Convert to dictionary representation matching API and frontend contract."""
        return {
            "positive": self.positive,
            "negative": self.negative,
            "uncertainty": self.uncertainty,
            "words": self.words,
            "net_tone": self.net_tone,
            "uncertainty_share": self.uncertainty_share,
        }


class LMDictionary:
    """Case-normalized Loughran-McDonald financial dictionary word sets."""

    def __init__(
        self,
        positive: Iterable[str],
        negative: Iterable[str],
        uncertainty: Iterable[str],
    ) -> None:
        self.positive: frozenset[str] = frozenset(
            w.strip().upper() for w in positive if w and w.strip()
        )
        self.negative: frozenset[str] = frozenset(
            w.strip().upper()
            for w in negative
            if w and w.strip() and w.strip().upper() not in FORBIDDEN_NEGATIVE_TERMS
        )
        self.uncertainty: frozenset[str] = frozenset(
            w.strip().upper() for w in uncertainty if w and w.strip()
        )


# -----------------------------------------------------------------------------
# Curated Standard Loughran-McDonald Financial Word Lists
# -----------------------------------------------------------------------------
_STANDARD_LM_POSITIVE: tuple[str, ...] = (
    "ABLE", "ABUNDANCE", "ABUNDANT", "ACCLAIM", "ACCLAIMED", "ACCOMPLISH", "ACCOMPLISHED",
    "ACCOMPLISHES", "ACCOMPLISHING", "ACCOMPLISHMENT", "ACCOMPLISHMENTS", "ACHIEVE",
    "ACHIEVED", "ACHIEVEMENT", "ACHIEVEMENTS", "ACHIEVES", "ACHIEVING", "ADEQUATE",
    "ADVANCEMENT", "ADVANCEMENTS", "ADVANCES", "ADVANCING", "ADVANTAGE", "ADVANTAGED",
    "ADVANTAGEOUS", "ADVANTAGEOUSLY", "ADVANTAGES", "ALLIANCE", "ALLIANCES", "ASSURE",
    "ASSURED", "ASSURES", "ASSURING", "ATTAIN", "ATTAINABLE", "ATTAINED", "ATTAINING",
    "ATTAINS", "ATTRACT", "ATTRACTED", "ATTRACTING", "ATTRACTION", "ATTRACTIVE",
    "ATTRACTIVELY", "ATTRACTIVENESS", "ATTRACTS", "BEAT", "BEATING", "BEATS", "BENEFICIAL",
    "BENEFICIALLY", "BENEFIT", "BENEFITED", "BENEFITING", "BENEFITS", "BEST", "BETTER",
    "BOLSTER", "BOLSTERED", "BOLSTERING", "BOLSTERS", "BOOM", "BOOMING", "BOOST", "BOOSTED",
    "BOOSTING", "BOOSTS", "BREAKTHROUGH", "BREAKTHROUGHS", "BRIGHT", "BRILLIANT", "COLLABORATE",
    "COLLABORATED", "COLLABORATES", "COLLABORATING", "COLLABORATION", "COLLABORATIONS",
    "COLLABORATIVE", "COMPLIMENT", "COMPLIMENTARY", "COMPLIMENTS", "CONFIDENCE", "CONFIDENT",
    "CONFIDENTLY", "CONSTRUCTIVE", "CONSTRUCTIVELY", "CREATIVE", "DELIGHT", "DELIGHTED",
    "DELIGHTFUL", "DISTINCTION",
    "DISTINCTIONS", "DISTINGUISHED", "DREAM", "DURABLE", "EASE", "EASIER", "EASILY",
    "EASY", "EFFECTIVE", "EFFECTIVELY", "EFFECTIVENESS", "EFFICIENCIES", "EFFICIENCY",
    "EFFICIENT", "EFFICIENTLY", "EMPOWER", "EMPOWERED", "EMPOWERING", "EMPOWERS",
    "ENABLE", "ENABLED", "ENABLES", "ENABLING", "ENHANCE", "ENHANCED", "ENHANCEMENT",
    "ENHANCEMENTS", "ENHANCES", "ENHANCING", "ENJOY", "ENJOYED", "ENJOYING", "ENJOYS",
    "ENTHUSIASM", "ENTHUSIASTIC", "EXCEL", "EXCELLED", "EXCELLENCE", "EXCELLENT",
    "EXCELLING", "EXCELS", "EXCEPTIONAL", "EXCEPTIONALLY", "EXCITE", "EXCITED", "EXCITEMENT",
    "EXCITING", "EXEMPLARY", "EXPAND", "EXPANDED", "EXPANDING", "EXPANDS", "EXPANSION",
    "EXPANSIONS", "FAVOR", "FAVORABLE", "FAVORABLY", "FAVORED", "FAVORING", "FAVORS",
    "GAIN", "GAINED", "GAINING", "GAINS", "GENERATE", "GENERATED", "GENERATES", "GENERATING",
    "GOOD", "GREAT", "GREATER", "GREATEST", "GREATLY", "GROW", "GROWING", "GROWN",
    "GROWS", "GROWTH", "GROWTHS", "HAPPY", "HIGHEST", "HONOR", "HONORED", "HONORING",
    "HONORS", "IMPRESSIVE", "IMPRESSIVELY", "IMPROVE", "IMPROVED", "IMPROVEMENT",
    "IMPROVEMENTS", "IMPROVES", "IMPROVING", "INCREASE", "INCREASED", "INCREASES",
    "INCREASING", "INCREASINGLY", "INNOVATE", "INNOVATED", "INNOVATES", "INNOVATING",
    "INNOVATION", "INNOVATIONS", "INNOVATIVE", "INTEGRITY", "LEADER", "LEADERS",
    "LEADERSHIP", "LEADING", "LUCRATIVE", "MOMENTUM", "OPTIMIZE", "OPTIMIZED", "OPTIMIZES",
    "OPTIMIZING", "OPTIMUM", "OUTPERFORM", "OUTPERFORMED", "OUTPERFORMING", "OUTPERFORMS",
    "OUTSTANDING", "PIONEER", "PIONEERED", "PIONEERING", "PIONEERS", "PLEASED", "PLEASING",
    "PLEASURE", "PLENTIFUL", "POPULAR", "POPULARITY", "POSITIVE", "POSITIVELY", "PREMIERE",
    "PREMIUM", "PRESTIGIOUS", "PROFIT", "PROFITABILITY", "PROFITABLE", "PROFITABLY",
    "PROFITED", "PROFITING", "PROFITS", "PROGRESS", "PROGRESSED", "PROGRESSES",
    "PROGRESSING", "PROGRESSION", "PROGRESSIVE", "PROSPER", "PROSPERED", "PROSPERING",
    "PROSPERITY", "PROSPEROUS", "REBOUND", "REBOUNDED", "REBOUNDING", "REBOUNDS", "RECORD",
    "RECORDS", "RECOVER", "RECOVERED", "RECOVERING", "RECOVERS", "RECOVERY", "REWARD",
    "REWARDED", "REWARDING", "REWARDS", "ROBUST", "ROBUSTLY", "ROBUSTNESS", "SATISFACTION",
    "SATISFACTORY", "SATISFY", "SAVE", "SAVED", "SAVING", "SAVINGS", "SEAMLESS",
    "SEAMLESSLY", "SMOOTH", "SMOOTHLY", "SOLID", "SOLIDITY", "SPECTACULAR", "STABILIZE",
    "STABILIZED", "STABILIZES", "STABILIZING", "STABLE", "STANDOUT", "STRENGTH",
    "STRENGTHEN", "STRENGTHENED", "STRENGTHENING", "STRENGTHENS", "STRENGTHS", "STRONG",
    "STRONGER", "STRONGEST", "STRONGLY", "SUCCEED", "SUCCEEDED", "SUCCEEDING", "SUCCEEDS",
    "SUCCESS", "SUCCESSES", "SUCCESSFUL", "SUCCESSFULLY", "SUPERIOR", "SURPASS",
    "SURPASSED", "SURPASSES", "SURPASSING", "SUSTAIN", "SUSTAINABILITY", "SUSTAINABLE",
    "SUSTAINED", "SUSTAINING", "SUSTAINS", "THRIVE", "THRIVED", "THRIVES", "THRIVING",
    "TREMENDOUS", "TRIUMPH", "TRIUMPHANT", "UNIQUE", "UNPRECEDENTED", "UPBEAT", "UPSCALE",
    "VALUABLE", "VALUE", "VALUED", "VALUES", "VICTORY", "VIGOR", "VIGOROUS", "VIGOROUSLY",
    "VITAL", "WIN", "WINNER", "WINNERS", "WINNING", "WINS", "WORTH", "WORTHWHILE",
)

_STANDARD_LM_NEGATIVE: tuple[str, ...] = (
    "ABANDON", "ABANDONED", "ABANDONING", "ABANDONMENT", "ADVERSE", "ADVERSELY",
    "ADVERSARIAL", "ADVERSITIES", "ADVERSITY", "AFFECT", "AGAINST", "ALLEGE", "ALLEGED",
    "ALLEGATION", "ALLEGATIONS", "ANNUL", "ANNULLED", "ANNULLING", "ANNULMENT", "ARREST",
    "ARREARAGE", "ARREARAGES", "BANKRUPT", "BANKRUPTCIES", "BANKRUPTCY", "CANCEL",
    "CANCELED", "CANCELING", "CANCELLATION", "CANCELLATIONS", "CATASTROPHIC", "CHOKE",
    "CHURN", "CLOSURE", "CLOSURES", "COLLAPSE", "COLLAPSED", "COLLAPSING", "COMPLAIN",
    "COMPLAINED", "COMPLAINING", "COMPLAINT", "COMPLAINTS", "COMPLICATE", "COMPLICATED",
    "COMPLICATES", "COMPLICATING", "COMPLICATION", "COMPLICATIONS", "CONCEAL", "CONCEALED",
    "CONCEALING", "CONCEALMENT", "CONSTRAIN", "CONSTRAINED", "CONSTRAINING", "CONSTRAINT",
    "CONSTRAINTS", "CRASH", "CRASHED", "CRASHES", "CRASHING", "CRISIS", "CURTAIL",
    "CURTAILED", "CURTAILING", "CURTAILMENT", "CURTAILMENTS", "DECLINE", "DECLINED",
    "DECLINES", "DECLINING", "DEFAULT", "DEFAULTED", "DEFAULTING", "DEFAULTS", "DEFECT",
    "DEFECTIVE", "DEFECTS", "DELAY", "DELAYED", "DELAYING", "DELAYS", "DEPLETE",
    "DEPLETED", "DEPLETING", "DEPLETION", "DEVALUE", "DEVALUED", "DEVALUES", "DEVALUING",
    "DILUTE", "DILUTED", "DILUTES", "DILUTING", "DILUTION", "DIMINISH", "DIMINISHED",
    "DIMINISHES", "DIMINISHING", "DISADVANTAGE", "DISADVANTAGES", "DISAPPEAR", "DISAPPEARED",
    "DISAPPEARS", "DISAPPOINT", "DISAPPOINTED", "DISAPPOINTING", "DISAPPOINTMENT",
    "DISAPPOINTMENTS", "DISCONTINUE", "DISCONTINUED", "DISCONTINUES", "DISCONTINUING",
    "DISCONTINUANCE", "DISCONTINUANCES", "DISMISS", "DISMISSED", "DISMISSING", "DISMISSAL",
    "DISMISSALS", "DISRUPT", "DISRUPTED", "DISRUPTING", "DISRUPTION", "DISRUPTIONS",
    "DISRUPTIVE", "DISPUTE", "DISPUTED", "DISPUTES", "DISPUTING", "DISTRESS", "DISTRESSED",
    "DISTRESSES", "DISTRESSING", "DIVEST", "DIVESTED", "DIVESTING", "DIVESTITURE",
    "DIVESTITURES", "DROP", "DROPPED", "DROPPING", "DROPS", "ELIMINATE", "ELIMINATED",
    "ELIMINATES", "ELIMINATING", "ELIMINATION", "ELIMINATIONS", "ERODE", "ERODED",
    "ERODES", "ERODING", "EROSION", "FAIL", "FAILED", "FAILING", "FAILS", "FAILURE",
    "FAILURES", "FALL", "FALLEN", "FALLING", "FALLS", "FLAW", "FLAWED", "FLAWS",
    "FORCE", "FORCED", "FORCES", "FORCING", "FORFEIT", "FORFEITED", "FORFEITURE",
    "FRAUD", "FRAUDULENT", "FRAUDS", "FREEZE", "FREEZES", "FREEZING", "FROZE", "FROZEN",
    "GRIEVANCE", "GRIEVANCES", "HALT", "HALTED", "HALTING", "HALTS", "HAMPER", "HAMPERED",
    "HAMPERING", "HAMPERS", "HARM", "HARMED", "HARMFUL", "HARMING", "HARMS", "HAZARD",
    "HAZARDOUS", "HAZARDS", "IMPEDE", "IMPEDED", "IMPEDES", "IMPEDING", "IMPEDIMENT",
    "IMPEDIMENTS", "IMPAIR", "IMPAIRED", "IMPAIRING", "IMPAIRMENT", "IMPAIRMENTS",
    "IMPAIRS", "IMPASS", "IMPRACTICABLE", "INDICT", "INDICTED", "INDICTING", "INDICTMENT",
    "INDICTMENTS", "INHIBIT", "INHIBITED", "INHIBITING", "INHIBITOR", "INHIBITORS",
    "INHIBITS", "INJURE", "INJURED", "INJURES", "INJURING", "INJURIOUS", "INJURY",
    "INJURIES", "INSOLVENT", "INSOLVENCY", "INTERFERE", "INTERFERED", "INTERFERENCE",
    "INTERFERES", "INTERFERING", "INTERRUPT", "INTERRUPTED", "INTERRUPTING", "INTERRUPTION",
    "INTERRUPTIONS", "INTERRUPTS", "INVALIDATE", "INVALIDATED", "INVALIDATES",
    "INVALIDATING", "INVALIDATION", "JEOPARDIZE", "JEOPARDIZED", "JEOPARDIZES",
    "JEOPARDIZING", "JEOPARDY", "LAPSE", "LAPSED", "LAPSES", "LAPSING", "LAYOFF",
    "LAYOFFS", "LITIGATION", "LITIGATIONS", "LOSE", "LOSES", "LOSING", "LOSS", "LOSSES",
    "LOST", "MALFUNCTION", "MISAPPROPRIATE", "MISAPPROPRIATED", "MISAPPROPRIATION",
    "MISCONDUCT", "MISUSE", "NEGATIVE", "NEGATIVELY", "NEGATIVITIES", "NEGATIVITY",
    "NEGLECT", "NEGLECTED", "NEGLECTING", "NEGLIGENCE", "NEGLIGENT", "PENALIZE",
    "PENALIZED", "PENALIZES", "PENALIZING", "PENALTIES", "PENALTY", "PERISH", "PERISHED",
    "PERISHES", "PERISHING", "POLLUTE", "POLLUTED", "POLLUTER", "POLLUTING", "POLLUTION",
    "PREJUDICE", "PREJUDICED", "PREJUDICES", "PREJUDICIAL", "PROBLEM", "PROBLEMATIC",
    "PROBLEMS", "PUNISH", "PUNISHABLE", "PUNISHED", "PUNISHES", "PUNISHING", "PUNISHMENT",
    "PUNISHERS", "RECALL", "RECALLED", "RECALLING", "RECALLS", "RECESSION", "RECESSIONS",
    "RESTRUCTURE", "RESTRUCTURED", "RESTRUCTURES", "RESTRUCTURING", "RESTRUCTURINGS",
    "RESTRICT", "RESTRICTED", "RESTRICTING", "RESTRICTION", "RESTRICTIONS", "RESTRICTIVE",
    "RESTRICTIVELY", "RESTRICTS", "RETARD", "RETARDED", "RETARDING", "RETARDS",
    "SABOTAGE", "SCANDAL", "SCANDALS", "SHRINK",
    "SHRINKAGE", "SHRINKING", "SHRINKS", "SHRUNKEN", "SLOWDOWN", "SLOWDOWNS", "STAGNATION",
    "STRAIN", "STRAINED", "STRAINING", "STRAINS", "STRIKE", "STRIKES", "STRIKING",
    "TERMINATE", "TERMINATED", "TERMINATES", "TERMINATING", "TERMINATION", "TERMINATIONS",
    "THREATEN", "THREATENED", "THREATENING", "THREATENS", "TROUBLE", "TROUBLED",
    "TROUBLES", "TROUBLESOME", "UNABLE", "UNAVOIDABLE", "UNDERPERFORM", "UNDERPERFORMED",
    "UNDERPERFORMING", "UNDERPERFORMS", "UNFAVORABLE", "UNFAVORABLY", "UNFAVOURABLE",
    "UNFORESEEN", "UNFORTUNATE", "UNFORTUNATELY", "UNFULFILLED", "UNLAWFUL", "UNLAWFULLY",
    "UNPROFITABLE", "UNPROFITABLY", "UNPROTECTED", "UNPROVEN", "UNQUALIFIED", "UNRELIABLE",
    "UNREST", "UNSAFE", "UNSALEABLE", "UNSETTLED", "UNSTABLE", "UNSUCCESSFUL",
    "UNSUCCESSFULLY", "DOWNTURN", "DOWNTURNS", "WRITEOFF", "WRITEOFFS", "WRITEDOWN",
    "WRITEDOWNS",
)

_STANDARD_LM_UNCERTAINTY: tuple[str, ...] = (
    "ALTER", "ALTERED", "ALTERING", "ALTERS", "ALTERNATE", "ALTERNATING", "AMBIGUOUS",
    "ANOMALIES", "ANOMALY", "ANTICIPATE", "ANTICIPATED", "ANTICIPATES", "ANTICIPATING",
    "ANTICIPATION", "APPARENT", "APPEAR", "APPEARED", "APPEARING", "APPEARS", "APPROXIMATE",
    "APPROXIMATED", "APPROXIMATELY", "APPROXIMATES", "APPROXIMATING", "APPROXIMATION",
    "APPROXIMATIONS", "ARBITRARY", "ASSUME", "ASSUMED", "ASSUMES", "ASSUMING",
    "ASSUMPTION", "ASSUMPTIONS", "BELIEVE", "BELIEVED", "BELIEVES", "BELIEVING",
    "CLARIFY", "CONCEIVABLE", "CONDITIONAL", "CONDITIONALLY", "CONTINGENCIES",
    "CONTINGENCY", "CONTINGENT", "CONTINGENTLY", "COULD", "DEPEND", "DEPENDED",
    "DEPENDENCE", "DEPENDENCIES", "DEPENDENCY", "DEPENDENT", "DEPENDING", "DEPENDS",
    "FLUCTUATE", "FLUCTUATED", "FLUCTUATES", "FLUCTUATING", "FLUCTUATION", "FLUCTUATIONS",
    "HIDDEN", "INDEFINITE", "INDEFINITELY", "INDETERMINATE", "INTANGIBLE", "INTANGIBLES",
    "LIKELIHOOD", "MAY", "MAYBE", "MIGHT", "NEARLY", "NONASSESSABLE", "OCCASIONAL",
    "OCCASIONALLY", "PENDING", "PERHAPS", "POSSIBLE", "POSSIBLY", "POSTULATE",
    "POSTULATED", "POSTULATES", "POSTULATING", "PRECAUTION", "PRECAUTIONARY", "PRECAUTIONS",
    "PREDICT", "PREDICTABILITY", "PREDICTED", "PREDICTING", "PREDICTION", "PREDICTIONS",
    "PREDICTIVE", "PREDICTOR", "PREDICTORS", "PREDICTS", "PRELIMINARY", "PRESUME",
    "PRESUMED", "PRESUMES", "PRESUMING", "PRESUMPTION", "PRESUMPTIONS", "PROBABILISTIC",
    "PROBABILITIES", "PROBABILITY", "PROBABLE", "PROBABLY", "RANDOM", "RANDOMLY",
    "RANDOMNESS", "RISK", "RISKS", "RISKY", "ROUGH", "ROUGHLY", "SELDOM", "SELDOMLY",
    "SOMETIMES", "SPECULATE", "SPECULATED", "SPECULATES", "SPECULATING", "SPECULATION",
    "SPECULATIONS", "SPECULATIVE", "SUGGEST", "SUGGESTED", "SUGGESTING", "SUGGESTS",
    "TENTATIVE", "TENTATIVELY", "UNCERTAIN", "UNCERTAINLY", "UNCERTAINTIES", "UNCERTAINTY",
    "UNCLEAR", "UNDECIDED", "UNDEFINED", "UNDETERMINED", "UNKNOWN", "UNPREDICTABLE",
    "UNPREDICTABILITY", "UNRESOLVED", "UNSURE", "UNTRIED", "VARIABLE", "VARIABLES",
    "VARY", "VARYING", "VOLATILE", "VOLATILITIES", "VOLATILITY",
)

_DEFAULT_LM_DICTIONARY = LMDictionary(
    positive=_STANDARD_LM_POSITIVE,
    negative=_STANDARD_LM_NEGATIVE,
    uncertainty=_STANDARD_LM_UNCERTAINTY,
)


def load_lm_dictionary(path: Path | str | None = None) -> LMDictionary:
    """Load Loughran-McDonald dictionary from JSON file if provided and valid, or default.

    Expected JSON schema (if custom file is supplied):
    {
        "positive": ["achieve", "grow", ...],
        "negative": ["loss", "decline", ...],
        "uncertainty": ["risk", "approximate", ...]
    }
    """
    if path is not None:
        p = Path(path)
        if p.is_file():
            try:
                content = p.read_text(encoding="utf-8")
                data = json.loads(content)
                if isinstance(data, dict):
                    pos = data.get("positive", [])
                    neg = data.get("negative", [])
                    unc = data.get("uncertainty", [])
                    return LMDictionary(positive=pos, negative=neg, uncertainty=unc)
            except Exception:
                pass
        return _DEFAULT_LM_DICTIONARY
    official = _load_official_master_csv()
    return official if official is not None else _DEFAULT_LM_DICTIONARY


_RESOURCES_DIR = Path(__file__).resolve().parents[3] / "resources"
_OFFICIAL_CACHE: list[LMDictionary | None] = []


def _load_official_master_csv() -> LMDictionary | None:
    """Load the official Loughran-McDonald Master Dictionary CSV if present in resources/.

    The file is free for academic use but not redistributed, so it is git-ignored.
    A word belongs to a category when its column holds a non-zero value (the year added).
    """
    if _OFFICIAL_CACHE:
        return _OFFICIAL_CACHE[0]
    result: LMDictionary | None = None
    files = sorted(_RESOURCES_DIR.glob("Loughran-McDonald_MasterDictionary_*.csv"))
    if files:
        import csv

        pos: list[str] = []
        neg: list[str] = []
        unc: list[str] = []
        try:
            with files[-1].open(encoding="utf-8", newline="") as f:
                for row in csv.DictReader(f):
                    w = (row.get("Word") or "").strip().upper()
                    if not w:
                        continue
                    if (row.get("Positive") or "0").strip() not in ("", "0"):
                        pos.append(w)
                    if (row.get("Negative") or "0").strip() not in ("", "0"):
                        neg.append(w)
                    if (row.get("Uncertainty") or "0").strip() not in ("", "0"):
                        unc.append(w)
            result = LMDictionary(positive=pos, negative=neg, uncertainty=unc)
        except Exception:
            result = None
    _OFFICIAL_CACHE.append(result)
    return result


def tone(text: str, d: LMDictionary) -> ToneResult:
    """Compute Loughran-McDonald financial tone counts and scores from raw text.

    Parameters
    ----------
    text : str
        Filing narrative, MD&A, or risk factor text to evaluate.
    d : LMDictionary
        Loughran-McDonald sentiment dictionary containing positive, negative, and uncertainty sets.

    Returns
    -------
    ToneResult
        Counts of positive, negative, uncertainty, and total words, alongside
        net_tone ((pos - neg) / (pos + neg)) and uncertainty_share (uncertainty / words).
    """
    if not text:
        return ToneResult(
            positive=0,
            negative=0,
            uncertainty=0,
            words=0,
            net_tone=None,
            uncertainty_share=None,
        )

    words_list = _WORD_REGEX.findall(text)
    total_words = len(words_list)
    pos = 0
    neg = 0
    unc = 0

    for w in words_list:
        uw = w.upper()
        if uw in d.positive:
            pos += 1
        if uw in d.negative:
            neg += 1
        if uw in d.uncertainty:
            unc += 1

    net_tone = (pos - neg) / (pos + neg) if (pos + neg) > 0 else None
    unc_share = unc / total_words if total_words > 0 else None

    return ToneResult(
        positive=pos,
        negative=neg,
        uncertainty=unc,
        words=total_words,
        net_tone=net_tone,
        uncertainty_share=unc_share,
    )


def section_tone(text: str, d: LMDictionary) -> ToneResult:
    """Loughran-McDonald tone of a single 10-K section (used for Item 7 MD&A).

    Alias of :func:`tone`. Empty text yields words == 0 and net_tone None, which callers
    must present as "unavailable", never as a neutral 0.
    """
    return tone(text, d)


def risk_intensity(text: str, d: LMDictionary) -> dict[str, Any]:
    """Negative and uncertainty word intensity per 1,000 words of Item 1A (risk factors).

    Returns
    -------
    dict
        {"negative_per_1k": float | None, "uncertainty_per_1k": float | None, "words": int}
        Both rates are None when the section has no words.
    """
    res = tone(text, d)
    if res.words == 0:
        return {"negative_per_1k": None, "uncertainty_per_1k": None, "words": 0}
    scale = 1000.0 / res.words
    return {
        "negative_per_1k": res.negative * scale,
        "uncertainty_per_1k": res.uncertainty * scale,
        "words": res.words,
    }
