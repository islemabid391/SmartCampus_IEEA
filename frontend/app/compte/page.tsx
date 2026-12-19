"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useAuth } from "@/src/components/auth/AuthProvider";
import { AuthFlow } from "@/src/components/auth/AuthFlow";
import { StarMark } from "@/src/components/ui/StarMark";

/** Page autonome d'identification : utile pour un lien direct depuis une démarche. */
export default function ComptePage() {
  const router = useRouter();
  const { user, completeAuth } = useAuth();

  if (user) {
    return (
      <main className="sc-standalone">
        <p className="sc-auth-lead">Vous êtes connecté en tant que {user.prenom} {user.nom}.</p>
        <Link href="/" className="sc-btn sc-btn-primary">Retourner à la conversation</Link>
      </main>
    );
  }

  return (
    <main className="sc-standalone">
      <div className="sc-brand">
        <StarMark size={28} className="sc-brand-star" />
        <p className="sc-brand-name">SmartCampus</p>
      </div>
      <AuthFlow
        onSuccess={async (result) => {
          await completeAuth(result.attached);
          router.push("/");
        }}
        onCancel={() => router.push("/")}
      />
    </main>
  );
}
