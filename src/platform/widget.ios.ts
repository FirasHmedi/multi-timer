import type { Timer } from '../lib/timer';

/** No home-screen widget on iOS (the widget is Android only). */
export function updateWidget(_timers: Timer[]): void {}
