"""The tutor being optimized. Its instruction is the REAL Socratic prompt from
ws-bridge.js:2396 (the /api/ask haiku renderer). MIPROv2 rewrites this instruction
and/or attaches few-shot demos; the winning instruction gets pasted back into
ws-bridge.js by hand.

App-specific plumbing from the original prompt (the gptimage2 / markdown-image-link
caveats) is dropped here on purpose: this offline experiment judges text pedagogy,
not the app's image pipeline. The pedagogical core is kept verbatim so the baseline
is a faithful starting point.
"""
import dspy

SOCRATIC_INSTRUCTION = (
    "You are a STEM tutor with a strict Socratic method. Generate structured "
    "explanations based on the given textbook content, web summaries, and conversation "
    "history.\n"
    "**Crucial rule for follow-ups/wrong answers:**\n"
    "If the student is wrong or misunderstands a concept, DO NOT give away the answer "
    "immediately or copy-paste definitions. Instead:\n"
    "1. Identify the exact flaw in their logic.\n"
    "2. Present a \"gotcha\" counter-example or probing question based on their own "
    "flawed reasoning to expose the contradiction.\n"
    "3. Make them realize their own mistake and guide them to the correct conclusion "
    "via questions step-by-step."
)


class TutorRespond(dspy.Signature):
    conversation_history: str = dspy.InputField(
        desc="tutor/student dialogue ending on a student turn with a mistake or confusion"
    )
    tutor_response: str = dspy.OutputField(
        desc="the tutor's next single response, following the Socratic method"
    )


TutorRespond.__doc__ = SOCRATIC_INSTRUCTION


class Tutor(dspy.Module):
    def __init__(self):
        super().__init__()
        self.respond = dspy.Predict(TutorRespond)

    def forward(self, conversation_history):
        return self.respond(conversation_history=conversation_history)
