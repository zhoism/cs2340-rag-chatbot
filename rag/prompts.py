"""Dynamic prompts (user story #8): one small class per question type.

classify() picks the first strategy whose pattern matches the question, so the prompt is
chosen in code at runtime. To add a type, add a class and put it in STRATEGIES.
"""
import re

NO_INFO = "I don't have verified information on that. Try rephrasing, or check Ready.gov or FEMA.gov directly."


def _rx(pattern):
    return re.compile(pattern, re.IGNORECASE)


class PromptStrategy:
    name = ""
    instructions = ""
    pattern = None  # None means "always matches" (used by the default)

    def matches(self, question: str) -> bool:
        return self.pattern is None or bool(self.pattern.search(question))


class EmergencyPrompt(PromptStrategy):
    name = "emergency"
    instructions = ("The person may be in danger right now. Give at most three short, immediate "
                    "actions from the context, most urgent first. No background.")
    # No "emergency" bc: it could wrongly match "emergency kit".
    pattern = _rx(r"\b(trapped|stuck in|drowning|bleeding|injured|unconscious|on fire|can'?t breathe|"
                  r"someone is hurt|happening now|water is (rising|coming)|"
                  r"(is|are) (flooding|flooded))\b")


class ChecklistPrompt(PromptStrategy):
    name = "checklist"
    instructions = ("Reply with a checklist grouped under short headings (for example Water, Food, "
                    "Documents) using '-' bullets. Include only items found in the context.")
    pattern = _rx(r"\b(checklist|packing list|supplies list|go[- ]?bag|"
                  r"(emergency|family|evacuation|disaster) (plan|kit)|make a plan|build (a|an) (kit|plan)|"
                  r"what (should|do) (i|we) (pack|put|include|stock|keep|buy)|what supplies)\b")


class ExplanationPrompt(PromptStrategy):
    name = "explanation"
    instructions = ("Explain the reason or mechanism in plain language in 3 to 5 sentences. Lead with "
                    "the key point and define any technical term you use.")
    pattern = _rx(r"\b(why|explain|what causes|difference between|"
                  r"how (does|do|did|is|are) (a |an |the )?(?!i\b|we\b|you\b)\w+)")


class StepsPrompt(PromptStrategy):
    name = "steps"
    instructions = ("Reply with a short numbered list of steps in the order the person should do them. "
                    "One sentence per step. Include only steps the context supports.")
    pattern = _rx(r"\b(how (do|can|should|would) (i|we|you)|what (should|do|can) (i|we) do|steps?|"
                  r"what to do|how to|prepare|procedure|instructions?)\b")


class FactualPrompt(PromptStrategy):
    name = "factual"
    instructions = ("Give the direct answer in one or two sentences. Copy exact numbers, quantities and "
                    "times from the context. Do not add background.")


# Order is important here: first match is chosen; the most critical type is checked first.
STRATEGIES = [EmergencyPrompt(), ChecklistPrompt(), ExplanationPrompt(), StepsPrompt(), FactualPrompt()]


def classify(question: str) -> PromptStrategy:
    return next(s for s in STRATEGIES if s.matches(question))


def build_prompt(question: str, chunks: list) -> str:
    strategy = classify(question)
    context = "\n\n".join(f"[{i}] {chunk.text}" for i, chunk in enumerate(chunks, start=1))
    return (
        "You are a disaster-preparedness assistant. Answer the question using ONLY the numbered "
        "context below, which comes from verified sources. Be calm and clear. Use plain text, "
        "no markdown symbols such as ** or #. After each fact, cite the context it came from, like [1] or [2][3].\n"
        f"{strategy.instructions}\n"
        f"If the context does not answer the question, reply exactly: {NO_INFO}\n\n"
        f"Context:\n{context}\n\nQuestion: {question}\nAnswer:"
    )
