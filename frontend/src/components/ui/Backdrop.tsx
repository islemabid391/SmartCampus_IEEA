/**
 * Fond de l'application : une photo du campus (public/background_napu.jpeg) ou, à défaut, un dégradé
 * aux couleurs de la marque, toujours flou et voilé pour que le texte reste lisible.
 * Une vidéo peut s'y ajouter : copiez-la dans public/ puis renseignez NEXT_PUBLIC_BACKGROUND_VIDEO=/background.mp4
 * (elle est masquée si l'utilisateur demande de réduire les animations).
 */
const VIDEO = process.env.NEXT_PUBLIC_BACKGROUND_VIDEO;

export function Backdrop() {
  return (
    <div className="sc-backdrop" aria-hidden="true">
      <div className="sc-backdrop-media" />
      {VIDEO ? (
        <video className="sc-backdrop-video" src={VIDEO} poster="/background_napu.jpeg" autoPlay muted loop playsInline />
      ) : null}
      <div className="sc-backdrop-stars" />
      <div className="sc-backdrop-veil" />
    </div>
  );
}
