import { useRef, useState } from "react";

type Question = { title: string; text: string; yes: string; action: () => Promise<void> };

/** A box that asks before something is changed. Gives the function that opens it, and the box. */
export function useQuestion(run: (action: () => Promise<void>) => void) {
  const [question, setQuestion] = useState<Question>();
  const dialog = useRef<HTMLDialogElement>(null);

  function confirm(question: Question) {
    setQuestion(question);
    dialog.current?.showModal();
  }

  const box = (
    <dialog ref={dialog} aria-labelledby="question">
      <form method="dialog">
        <h2 id="question">{question?.title}</h2>
        <p>{question?.text}</p>
        <div className="row">
          <button className="btn alt">Keep it</button>
          <button className="btn" onClick={() => run(question!.action)}>
            {question?.yes}
          </button>
        </div>
      </form>
    </dialog>
  );
  return [confirm, box] as const;
}
