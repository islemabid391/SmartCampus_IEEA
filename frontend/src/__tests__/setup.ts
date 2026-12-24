import "@testing-library/jest-dom/vitest";
import { afterEach, vi } from "vitest";
import { cleanup } from "@testing-library/react";

// Hors de Next.js, le routeur de l'App Router n'est pas monté : on fournit un routeur factice.
export const routeur = { push: vi.fn(), replace: vi.fn(), back: vi.fn(), refresh: vi.fn(), prefetch: vi.fn() };
vi.mock("next/navigation", () => ({
  useRouter: () => routeur,
  usePathname: () => "/",
  useSearchParams: () => new URLSearchParams(),
}));

// jsdom n'implémente pas <dialog> modal : on simule l'ouverture et la fermeture.
HTMLDialogElement.prototype.showModal = function showModal() {
  this.setAttribute("open", "");
};
HTMLDialogElement.prototype.close = function close() {
  this.removeAttribute("open");
  this.dispatchEvent(new Event("close"));
};
Element.prototype.scrollIntoView = () => {};

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
  window.localStorage.clear();
});
