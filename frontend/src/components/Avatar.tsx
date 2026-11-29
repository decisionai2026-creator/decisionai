// The user's photo, or their initials on the accent colour.
export function Avatar({ name, src, size = 32 }: { name: string; src?: string; size?: number }) {
  const initials = name.split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0]).join('').toUpperCase() || '?';
  const style = { width: size, height: size, fontSize: Math.round(size * 0.4) };
  return src
    ? <img className="avatar" src={src} alt="" style={style} />
    : <span className="avatar" aria-hidden="true" style={style}>{initials}</span>;
}
