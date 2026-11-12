from src.agent5 import prompts
from src.agent5.channels import get_spec
from tests.agent5.helpers import COURSE, brief


def test_system_prompt_states_the_hard_rules():
    for needle in ["ONLY the course facts", "Numbers you may use", "guarantees", "No links", "No placeholders",
                   "aligned with", "OFFER or CALL TO ACTION", "nothing else"]:
        assert needle in prompts.SYSTEM


def test_channel_prompt_carries_the_facts_the_campaign_and_the_format():
    p = prompts.channel_prompt(get_spec("email"), brief(offer="Group of 1500 EGP", cta="Reserve your seat"), COURSE)
    for needle in ["Title: Medical Coding Basics", "Training hours: 30", "Modules (3): Anatomy; Coding Rules; Practice Lab",
                   "aligned with AHIMA", "Audience to speak to: Newly hired nurses", "OFFER: Group of 1500 EGP",
                   "Numbers you may use: 30, 3, 1500", "Write exactly 2 variations", "SUBJECT (required, at most 70",
                   "### 1\nSUBJECT: ...\nPREVIEW: ...\nBODY: ...", "friendly English"]:
        assert needle in p, needle
    assert 'contain this call to action word for word: "Reserve your seat"' in p


def test_cta_instructions_depend_on_the_channel_and_on_whether_a_cta_was_given():
    social = prompts.channel_prompt(get_spec("social_caption"), brief(cta="Reserve your seat"), COURSE)
    assert 'Where it fits, use this call to action word for word: "Reserve your seat"' in social
    none = prompts.channel_prompt(get_spec("whatsapp"), brief(), COURSE)
    assert "No call to action was given" in none and "CALL TO ACTION: none given" in none


def test_arabic_briefs_ask_for_arabic_text_but_english_labels():
    p = prompts.channel_prompt(get_spec("whatsapp"), brief(language="ar"), COURSE)
    assert "Modern Standard Arabic" in p and "labels" in p and "English exactly as shown" in p


def test_strategy_prompt_budget_handling():
    with_budget = prompts.strategy_prompt(brief(budget=5000, channels=["whatsapp", "email"]), COURSE)
    assert "Budget: 5,000 EGP" in with_budget and "PERCENTAGES only" in with_budget
    assert "Goal, Message, Channel plan, Timeline, Measuring results, Budget" in with_budget
    assert "WhatsApp promotional message, Email marketing content" in with_budget
    without = prompts.strategy_prompt(brief(), COURSE)
    assert "Budget: none given" in without and "do not mention money" in without and "Budget," not in without


def test_retry_message_lists_problems_and_the_previous_answer_and_caps_the_list():
    msg = prompts.retry_message([f"problem {i}" for i in range(15)], "  old answer  ")
    assert "- problem 0" in msg and "- problem 11" in msg and "problem 12" not in msg and "(and 3 more)" in msg
    assert "old answer" in msg and "fixing every problem" in msg