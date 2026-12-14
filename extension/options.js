const url = document.getElementById('url')
chrome.storage.sync.get('appUrl').then(({ appUrl }) => { url.value = appUrl || 'http://localhost:8000' })
document.getElementById('save').onclick = async () => {
  await chrome.storage.sync.set({ appUrl: url.value.trim() })
  document.getElementById('msg').textContent = 'Saved ✓'
}
