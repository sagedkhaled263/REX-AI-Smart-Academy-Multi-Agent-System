"""Writes the campaign: for each channel ask the model, parse, validate, and retry with the validators'
complaints. 'LLM proposes, code disposes.'

The model is a plain function `llm(system, user) -> text` (see llm.py), so tests use a scripted fake and
never touch the network. If every attempt fails, the BEST attempt (fewest problems) is kept with its
warnings attached; the campaign then cannot be approved until a person fixes or regenerates it."""
from __future__ import annotations

from typing import Callable

from . import config, prompts, validators
from .channels import ChannelSpec, plan
from .parser import clean_markdown, parse_variations
from .schemas import Brief, Campaign, ChannelContent, CourseFacts, Strategy, Variation

LLMCall = Callable[[str, str], str]
Progress = Callable[[str], None]


def _ask(llm: LLMCall, system: str, user: str) -> tuple[str, str | None]:
    """(text, error). A failed model call (rate limit, network, bad key) is a problem, not a crash."""
    try:
        return str(llm(system, user)), None
    except Exception as exc:                      # the SDK raises many types; all mean 'no answer this time'
        return "", f"The model call failed: {exc}"


def _assess(spec: ChannelSpec, parsed: list[dict[str, str]], brief: Brief, course: CourseFacts
            ) -> tuple[list[Variation], list[str]]:
    """Variations with their warnings, plus problems with the set. Extra variations are dropped."""
    parsed = parsed[:spec.variations]
    variations = [Variation(parts=p, warnings=validators.check_parts(spec, p, brief, course)) for p in parsed]
    return variations, validators.check_variations(spec, parsed)


def _count(variations: list[Variation], set_problems: list[str]) -> int:
    return sum(len(v.warnings) for v in variations) + len(set_problems)


def _feedback(variations: list[Variation], set_problems: list[str], model_error: str | None) -> list[str]:
    out = [model_error] if model_error else []
    out += set_problems
    for i, v in enumerate(variations, 1):
        out += [f"Variation {i}: {w}" for w in v.warnings]
    return out


def write_channel(spec: ChannelSpec, brief: Brief, course: CourseFacts, llm: LLMCall,
                  max_attempts: int = config.MAX_ATTEMPTS) -> ChannelContent:
    if max_attempts < 1:
        raise ValueError("max_attempts must be at least 1.")
    user = prompts.channel_prompt(spec, brief, course)
    best: ChannelContent | None = None
    best_count = 10 ** 9
    extra = ""
    for _ in range(max_attempts):
        raw, error = _ask(llm, prompts.SYSTEM, user + extra)
        variations, set_problems = _assess(spec, parse_variations(raw, spec), brief, course) if not error else ([], [])
        if not error and not variations:
            error = "The answer had no readable variations. Use the exact format with '### 1' and the labels."
        problems = _feedback(variations, set_problems, error)
        count = _count(variations, set_problems) + (1 if error else 0)
        if count < best_count:
            best_count = count
            best = ChannelContent(channel=spec.key, variations=variations,
                                  warnings=([error] if error else []) + set_problems)
        if count == 0:
            break
        extra = prompts.retry_message(problems, raw) if raw else ""
    return best


def write_strategy(brief: Brief, course: CourseFacts, llm: LLMCall,
                   max_attempts: int = config.MAX_ATTEMPTS) -> Strategy:
    if max_attempts < 1:
        raise ValueError("max_attempts must be at least 1.")
    user = prompts.strategy_prompt(brief, course)
    best: Strategy | None = None
    best_count = 10 ** 9
    extra = ""
    for _ in range(max_attempts):
        raw, error = _ask(llm, prompts.SYSTEM, user + extra)
        text = clean_markdown(raw)
        problems = [error] if error else validators.check_strategy(text, brief, course)
        if len(problems) < best_count:
            best_count, best = len(problems), Strategy(text=text, warnings=problems)
        if not problems:
            break
        extra = prompts.retry_message(problems, raw) if raw else ""
    return best


def build_campaign(brief: Brief, course: CourseFacts, llm: LLMCall, max_attempts: int = config.MAX_ATTEMPTS,
                   on_progress: Progress | None = None) -> Campaign:
    """The whole campaign: the strategy, then every channel from `plan(brief)`."""
    say = on_progress or (lambda _msg: None)
    say("strategy")
    strategy = write_strategy(brief, course, llm, max_attempts)
    channels = []
    for spec in plan(brief):
        say(spec.key)
        channels.append(write_channel(spec, brief, course, llm, max_attempts))
    return Campaign(brief=brief, course=course, strategy=strategy, channels=channels)



def rewrite(campaign: Campaign, target: str, llm: LLMCall, max_attempts: int = config.MAX_ATTEMPTS) -> Campaign:
    """A new version of ONE part of the campaign: 'strategy' or a channel key. Everything else is kept,
    so regenerating one weak channel does not throw away copy the reviewer already likes."""
    if target == "strategy":
        return campaign.model_copy(update={"strategy": write_strategy(campaign.brief, campaign.course, llm, max_attempts)})
    specs = {spec.key: spec for spec in plan(campaign.brief)}
    if target not in specs:
        raise ValueError(f"There is nothing called '{target}' in this campaign.")
    fresh = write_channel(specs[target], campaign.brief, campaign.course, llm, max_attempts)
    return campaign.model_copy(update={"channels": [fresh if c.channel == target else c for c in campaign.channels]})