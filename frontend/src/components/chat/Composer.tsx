"use client";

import { useState, type FormEvent, type KeyboardEvent, type RefObject } from "react";

type ComposerProps = {
  onSend: (text: string) => Promise<unknown> | void;
  disabled?: boolean;
  placeholder: string;
  textareaRef: RefObject<HTMLTextAreaElement | null>;
};

export function Composer({ onSend, disabled, placeholder, textareaRef }: ComposerProps) {
  const [value, setValue] = useState("");

  function resize(element: HTMLTextAreaElement) {
    element.style.height = "auto";
    element.style.height = `${Math.min(element.scrollHeight, 176)}px`;
  }

  async function submit(event?: FormEvent) {
    event?.preventDefault();
    const text = value.trim();
    if (!text || disabled) return;
    setValue("");
    if (textareaRef.current) textareaRef.current.style.height = "auto";
    await onSend(text);
  }

  function onKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      void submit();
    }
  }

  return (
    <form className="sc-composer" onSubmit={submit}>
      <label htmlFor="sc-message" className="sc-sr-only">
        Votre message
      </label>
      <textarea
        id="sc-message"
        ref={textareaRef}
        value={value}
        rows={1}
        dir="auto"
        placeholder={placeholder}
        onChange={(event) => {
          setValue(event.target.value);
          resize(event.target);
        }}
        onKeyDown={onKeyDown}
      />
      <button type="submit" className="sc-send" disabled={disabled || !value.trim()}>
        <span>Envoyer</span>
        <svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true" focusable="false">
          <path d="M2 8h11M9 3.5 13.5 8 9 12.5" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
      </button>
    </form>
  );
}
