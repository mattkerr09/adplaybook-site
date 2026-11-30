const picker = document.getElementById("picture-size-picker");
const input = document.getElementById("picture-size-file");
const result = document.getElementById("picture-size-result");
let selection = 0;

input.addEventListener("change", async () => {
  const current = ++selection;
  const file = input.files[0];
  result.textContent = "";
  if (!file) return;

  const url = URL.createObjectURL(file);
  const picture = new Image();
  try {
    picture.src = url;
    await picture.decode();
    if (current === selection) {
      result.textContent = `${picture.naturalWidth} by ${picture.naturalHeight} pixels.`;
    }
  } catch {
    if (current === selection) result.textContent = "This picture could not be read. Try another file.";
  } finally {
    URL.revokeObjectURL(url);
  }
});

picker.hidden = false;
