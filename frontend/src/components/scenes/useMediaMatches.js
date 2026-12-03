import { useEffect, useState } from 'react';

export default function useMediaMatches(query, defaultValue = false) {
  const [matches, setMatches] = useState(() => window.matchMedia?.(query)?.matches ?? defaultValue);
  useEffect(() => {
    const media = window.matchMedia?.(query);
    if (!media) return undefined;
    const update = () => setMatches(media.matches);
    update();
    media.addEventListener('change', update);
    return () => media.removeEventListener('change', update);
  }, [query]);
  return matches;
}
