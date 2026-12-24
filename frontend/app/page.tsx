"use client";

import { useEffect, useState } from "react";
import { ChatApp } from "@/src/components/chat/ChatApp";
import { getAccessToken, getMe } from "@/src/lib/auth";

export default function Home() {
  const [allowed, setAllowed] = useState(false);

  useEffect(() => {
    let active = true;

    if (!getAccessToken()) {
      Promise.resolve().then(() => {
        if (active) setAllowed(true);
      });
      return () => {
        active = false;
      };
    }

    getMe()
      .then((me) => {
        if (!active) return;
        const role = me.role?.toLowerCase().trim();
        if (role === "responsable") {
          window.location.replace("/backoffice");
          return;
        }
        setAllowed(true);
      })
      .catch(() => {
        if (active) setAllowed(true);
      });

    return () => {
      active = false;
    };
  }, []);

  if (!allowed) {
    return (
      <div className="sc-shell">
        <div className="sc-card">Vérification…</div>
      </div>
    );
  }

  return <ChatApp />;
}
