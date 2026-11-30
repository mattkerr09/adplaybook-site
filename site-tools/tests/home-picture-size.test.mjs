import assert from "node:assert/strict";
import { resolveObjectURL } from "node:buffer";
import test from "node:test";

test("the Home checker reads image sizes locally and ignores an older selection", async () => {
  let change;
  const picker = { hidden: true };
  const input = {
    files: [],
    addEventListener(name, handler) {
      assert.equal(name, "change");
      change = handler;
    },
  };
  const result = {};
  const pending = [];
  const elements = {
    "picture-size-picker": picker,
    "picture-size-file": input,
    "picture-size-result": result,
  };
  globalThis.document = { getElementById: id => elements[id] };
  globalThis.Image = class {
    decode() {
      return new Promise((resolve, reject) => pending.push({ picture: this, resolve, reject }));
    }
  };
  try {
    await import("../home/picture-size.mjs");
    assert.equal(picker.hidden, false);
    input.files = [new Blob()];
    const older = change();
    input.files = [new Blob()];
    const newer = change();
    const [first, second] = pending;
    second.picture.naturalWidth = 640;
    second.picture.naturalHeight = 480;
    second.resolve();
    await newer;
    first.reject();
    await older;
    assert.equal(result.textContent, "640 by 480 pixels.");
    assert.equal(resolveObjectURL(second.picture.src), undefined);

    const unreadable = change();
    pending.at(-1).reject();
    await unreadable;
    assert.match(result.textContent, /could not be read/);
    input.files = [];
    await change();
    assert.equal(result.textContent, "");
  } finally {
    delete globalThis.document;
    delete globalThis.Image;
  }
});
