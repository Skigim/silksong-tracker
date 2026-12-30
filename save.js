// Reads Silksong save files in the browser. Nothing here sends anything anywhere.
const KEY = new TextEncoder().encode('UKu52ePUBwetZ9wNX88o54dnfKRu0T1l');
const START = 22; // a .NET header, then the text's length and the text

// The game uses AES-ECB, which browsers do not offer. CBC with a zero IV gives the same blocks, each XORed with the encrypted block before it.
async function decrypt(data) {
  const use = name => crypto.subtle.importKey('raw', KEY, 'AES-CBC', false, [name]);
  // CBC insists on valid padding, so add the encrypted block that decrypts to a whole block of it
  const pad = new Uint8Array(await crypto.subtle.encrypt({name: 'AES-CBC', iv: data.slice(-16)}, await use('encrypt'), new Uint8Array()));
  const padded = new Uint8Array(data.length + 16);
  padded.set(data);
  padded.set(pad, data.length);
  const out = new Uint8Array(await crypto.subtle.decrypt({name: 'AES-CBC', iv: new Uint8Array(16)}, await use('decrypt'), padded));
  for (let i = 16; i < out.length; i++) out[i] ^= data[i - 16];
  return out.subarray(0, out.length - out.at(-1));
}

/** The save in a file's bytes. Throws if they hold anything else, restore points included. */
export async function decode(bytes) {
  let at = START, length = 0, shift = 0, byte;
  do {
    byte = bytes[at++];
    length += (byte & 127) * 2 ** shift;
    shift += 7;
  } while (byte > 127 && shift < 35);
  if (!(length > 0 && at + length <= bytes.length)) throw Error('not a Silksong save');
  const text = atob(new TextDecoder().decode(bytes.subarray(at, at + length)));
  const save = JSON.parse(new TextDecoder('utf-8', {fatal: true}).decode(await decrypt(Uint8Array.from(text, c => c.charCodeAt(0)))));
  if (!save?.playerData || !save.sceneData) throw Error('not a save slot');
  return save;
}

/** {slot: {saved, save}} with the newest save of each slot in the files. Copies made by a sync share a date, so the longer play time wins. */
export async function newest(files) {
  const slots = {};
  for (const file of files) {
    if (file.size > 20e6) continue;
    let save;
    try { save = await decode(new Uint8Array(await file.arrayBuffer())); } catch { continue; } // the Xbox folder mixes in other files
    const slot = save.playerData.profileID, saved = file.lastModified / 1000, old = slots[slot];
    if (!Number.isInteger(slot) || slot < 1 || slot > 9) continue;
    if (!old || saved > old.saved || saved === old.saved && save.playerData.playTime > old.save.playerData.playTime) slots[slot] = {saved, save};
  }
  return slots;
}
