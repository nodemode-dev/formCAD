import { expect, it } from 'vitest';
import { Book, optionPlain } from '../../src/ui/i18n/match';

it('engine messages are shown translated while names, options and typed text stay as they are', () => {
  const book = new Book();
  book.add([
    ['No profile {1} in the catalogue.', 'Kein Profil {1} im Katalog.'],
    ['Layer "{1}" is in use ({2} objects or references) and cannot be deleted.', '{2} Objekte benutzen den Layer "{1}".'],
    ['Specify next point', 'Nächsten Punkt angeben'],
    ['Enter layer name', 'Layernamen eingeben'],
    ['Enter {1}', '{1} eingeben'],
    ['Command', 'Befehl'],
    ['Body {1}', 'Körper {1}'],
    ['No objects found.', 'Keine Objekte gefunden.'],
  ]);
  book.add([['or', 'oder'], ['Wall', 'Wand']], true);
  const say = (s: string): string => book.find(s, 'message') ?? s;
  const line = (s: string): string => book.prompt(s, say, (x) => book.has(x)) ?? s;

  expect(book.find('No profile HEA 200 in the catalogue.', 'page')).toBe('Kein Profil HEA 200 im Katalog.');
  expect(book.find('Layer "No objects found." is in use (3 objects or references) and cannot be deleted.', 'page')).toBe('3 Objekte benutzen den Layer "No objects found.".');
  expect(line('Specify next point or [Close/Undo] <No objects found.>: Undo')).toBe('Nächsten Punkt angeben oder [Close/Undo] <No objects found.>: Undo');
  expect(line('Enter layer name: No objects found.')).toBe('Layernamen eingeben: No objects found.');
  expect(line('Command: LINE')).toBe('Befehl: LINE');

  for (const name of ['Wall', 'Body shop', 'Enter here', 'or', 'A note: no objects were found by Eva.']) expect(book.find(name, 'page')).toBeUndefined();
  expect(book.find('No objects found. Ask Eva.', 'page')).toBeUndefined();
  expect(['eXit', 'moveUp', 'bottom Right', 'OFF'].map(optionPlain)).toEqual(['Exit', 'Move up', 'Bottom right', 'OFF']);
});
