const video = document.getElementById('video');
const canvas = document.getElementById('canvas');
const captureBtn = document.getElementById('captureBtn');
const resultInfo = document.getElementById('info');
const previewImg = document.getElementById('preview');
const consumeBtn = document.getElementById('consumeBtn');

let lastDetection = null;

// request camera
async function startCamera() {
  try {
    const stream = await navigator.mediaDevices.getUserMedia({ video: true, audio: false });
    video.srcObject = stream;
  } catch (err) {
    alert('Could not access camera: ' + err);
  }
}
startCamera();

captureBtn.addEventListener('click', async () => {
  // draw current frame to canvas
  const ctx = canvas.getContext('2d');
  ctx.drawImage(video, 0, 0, canvas.width, canvas.height);

  canvas.toBlob(async (blob) => {
    const form = new FormData();
    form.append('image', blob, 'capture.jpg');

    resultInfo.innerText = 'Detecting...';
    previewImg.style.display = 'none';
    consumeBtn.style.display = 'none';

    try {
      const resp = await fetch('/detect', { method: 'POST', body: form });
      const data = await resp.json();
      if (data.error) {
        resultInfo.innerText = 'Error: ' + data.error;
        return;
      }
      if (!data.food) {
        resultInfo.innerText = 'No food detected.';
        lastDetection = null;
        return;
      }
      // show result
      lastDetection = data;
      previewImg.src = data.image_url;
      previewImg.style.display = 'block';

      let info = `Food: <b>${data.food}</b> (confidence ${(data.conf*100).toFixed(1)}%)<br>`;
      if (data.calories !== null) {
        info += `Estimated calories: <b>${data.calories} kcal</b> (portion ${data.portion_g} g, ${data.kcal_per_100g} kcal/100g)`;
      } else {
        info += 'Calories: <i>unknown</i> (not in local DB)';
      }
      resultInfo.innerHTML = info;
      consumeBtn.style.display = 'inline-block';
    } catch (err) {
      resultInfo.innerText = 'Network error: ' + err;
    }
  }, 'image/jpeg', 0.9);
});

consumeBtn.addEventListener('click', async () => {
  if (!lastDetection) { alert('No detection to log'); return; }
  let payload = {
    user_id: 1,
    food_name: lastDetection.food,
    calories: lastDetection.calories || 0,
    weight_g: lastDetection.portion_g || 0
  };
  try {
    const resp = await fetch('/consume', { method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify(payload) });
    const data = await resp.json();
    if (data.status === 'ok') {
      alert('Logged! Today total: ' + data.today_total + ' kcal');
    } else {
      alert('Error logging: ' + JSON.stringify(data));
    }
  } catch (err) {
    alert('Network error: ' + err);
  }
});
