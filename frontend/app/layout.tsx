import type { Metadata } from "next";
import { Bricolage_Grotesque, Noto_Naskh_Arabic, Source_Serif_4 } from "next/font/google";
import { AuthProvider } from "@/src/components/auth/AuthProvider";
import { Backdrop } from "@/src/components/ui/Backdrop";
import "./globals.css";

const ui = Bricolage_Grotesque({
  subsets: ["latin", "latin-ext"],
  variable: "--font-ui",
  display: "swap",
});

const reading = Source_Serif_4({
  subsets: ["latin", "latin-ext"],
  variable: "--font-reading",
  display: "swap",
});

const arabic = Noto_Naskh_Arabic({
  subsets: ["arabic"],
  variable: "--font-arabic",
  display: "swap",
});

export const metadata: Metadata = {
  title: "SmartCampus, assistant d'orientation",
  description:
    "Posez vos questions sur les formations de l'IIT, de l'ISB et de l'ISA. Réponses appuyées sur les documents officiels, avec leurs sources.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="fr" className={`${ui.variable} ${reading.variable} ${arabic.variable}`}>
      <body>
        <Backdrop />
        <AuthProvider>{children}</AuthProvider>
      </body>
    </html>
  );
}
