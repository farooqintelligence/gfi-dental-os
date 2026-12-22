'use client';

import { useEffect } from 'react';

export default function LegacyTokenCleanup() {
  useEffect(() => {
    window.localStorage.removeItem('access_token');
  }, []);

  return null;
}
