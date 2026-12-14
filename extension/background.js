// Right-click selected text -> "Analyze with SkillMatch AI" -> opens your SkillMatch site with the text prefilled.
// The extension never reads a page by itself: it only receives text the user explicitly selected.
const DEFAULT_URL = 'http://localhost:8000'
const MAX_CHARS = 20000

async function appUrl() {
  const { appUrl } = await chrome.storage.sync.get('appUrl')
  return (appUrl || DEFAULT_URL).replace(/\/+$/, '')
}

chrome.runtime.onInstalled.addListener(() => {
  chrome.contextMenus.create({
    id: 'skillmatch-analyze',
    title: 'Analyze with SkillMatch AI',
    contexts: ['selection'],
  })
})

chrome.contextMenus.onClicked.addListener(async (info) => {
  if (info.menuItemId !== 'skillmatch-analyze' || !info.selectionText) return
  const text = info.selectionText.slice(0, MAX_CHARS)
  chrome.tabs.create({ url: (await appUrl()) + '/#jd=' + encodeURIComponent(text) })
})

chrome.action.onClicked.addListener(async () => {
  chrome.tabs.create({ url: await appUrl() })
})
