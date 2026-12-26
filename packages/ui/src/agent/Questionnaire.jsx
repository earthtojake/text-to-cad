import { useState } from "react";
import { ArrowLeft, X } from "lucide-react";
import { Button } from "../primitives/button.jsx";
import { Input } from "../primitives/input.jsx";
import { useI18n } from "../i18n/index.js";

/** The in-chat questionnaire shown when the agent pauses on `ask_questions`.
 *
 * One question at a time: clicking an option records it and advances; Back
 * returns to the previous question (earlier answers are kept). Answering the
 * last question calls `onSubmit` with every answer. The small close button
 * in the upper right dismisses the panel without submitting — the questions
 * stay pending server-side and reappear when the chat is reopened. */
export function Questionnaire({ questions, busy = false, onSubmit, onClose }) {
  const { t } = useI18n();
  const [index, setIndex] = useState(0);
  const [answers, setAnswers] = useState({});
  const [freeText, setFreeText] = useState("");
  const current = questions[index];
  const isLast = index === questions.length - 1;

  const advance = (questionId, answer) => {
    const next = { ...answers, [questionId]: answer };
    setAnswers(next);
    setFreeText("");
    if (isLast) {
      onSubmit(questions.map(question => ({ questionId: question.id, answer: next[question.id] })));
    } else {
      setIndex(previous => previous + 1);
    }
  };

  const goBack = () => {
    setFreeText("");
    setIndex(previous => Math.max(0, previous - 1));
  };

  return <section data-agent-questionnaire="" aria-label={t("agent.questions")}
    className="shrink-0 rounded-[calc(var(--cad-radius-control)+6px)] border border-border bg-background/90 p-3 backdrop-blur">
    <div className="flex items-center gap-2">
      <h3 className="text-ui font-medium">{t("agent.questions")}</h3>
      <span className="text-xs text-muted-foreground">
        {t("agent.questionsProgress", { current: index + 1, total: questions.length })}
      </span>
      <Button type="button" variant="ghost" size="icon-xs" className="ml-auto size-control shrink-0"
        aria-label={t("agent.questionsClose")} disabled={busy} onClick={onClose}>
        <X className="size-4" aria-hidden="true" />
      </Button>
    </div>
    {current ? <>
      <p data-agent-question={current.id} className="mt-2 text-ui">{current.question}</p>
      <div className="mt-2 flex flex-col items-start gap-1.5">
        {current.options.map(option => <Button key={option.value} type="button" variant="outline" size="sm"
          data-agent-question-option={option.value} disabled={busy}
          aria-pressed={answers[current.id] === option.value}
          onClick={() => advance(current.id, option.value)}>
          {option.label}
        </Button>)}
        {current.allowFreeText ? <form className="flex w-full items-center gap-1.5"
          onSubmit={event => {
            event.preventDefault();
            if (freeText.trim()) advance(current.id, freeText.trim());
          }}>
          <Input value={freeText} disabled={busy} aria-label={t("agent.questionsCustom")}
            placeholder={t("agent.questionsCustom")} onChange={event => setFreeText(event.target.value)} />
          <Button type="submit" variant="secondary" size="sm" disabled={busy || !freeText.trim()}>
            {t("agent.questionsUseAnswer")}
          </Button>
        </form> : null}
      </div>
      {index > 0 ? <Button type="button" variant="ghost" size="sm" className="mt-2"
        disabled={busy} onClick={goBack}>
        <ArrowLeft className="size-4" aria-hidden="true" />{t("agent.questionsBack")}
      </Button> : null}
    </> : null}
  </section>;
}
