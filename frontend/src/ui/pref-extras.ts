export interface NavigationRows { mouse: HTMLElement[]; puck: HTMLElement[] }

export const prefExtras: { navigation: ((sync: (fn: () => void) => void) => NavigationRows) | null } = { navigation: null };
