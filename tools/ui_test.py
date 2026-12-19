from playwright.sync_api import sync_playwright
from pathlib import Path
from time import perf_counter
import csv
import io,zipfile
root=Path(__file__).resolve().parents[1]
with sync_playwright() as p:
 b=p.chromium.launch(channel="chrome",headless=True)
 page=b.new_page(viewport={"width":1450,"height":925})
 page.set_default_timeout(35000)
 page.goto('http://127.0.0.1:19009/')
 L=page.locator
 def snap(name):
  page.wait_for_timeout(450)
  page.screenshot(path=str(root/'docs/screens'/(name+'.png')))
 def click(name): page.get_by_text(name,exact=True).first.click()
 click('跳过引导')
 L('article .open').first.wait_for()
 click('导入图片')
 snap('01-批次换图')
 page.keyboard.press("Escape")
 for i,q in enumerate(['穿红外套、背黑色双肩包的人','西门上午 9 点到 11 点背蓝色双肩包的人']):
  L('input[placeholder^=输入中文描述]').first.fill(q)
  with page.expect_response('**/api/search') as r:
   start=perf_counter()
   L('.search-submit').click()
  item=r.value.json()['items'][0]
  L('article[data-image-id="%s"] img'%item['id']).first.evaluate('(e)=>e.decode()')
  print(q,item['ref'],round(perf_counter()-start,3))
  if i: assert item['camera_id']=='CAM-02' and '09'<=item['captured_at'][11:13]<'11'
  snap(['02-中文检索','03-时间点位'][i])
 L('article .open').first.click()
 click('标记已复核')
 page.get_by_text('撤销复核',exact=True).wait_for()
 snap('04-原图复核')
 with page.expect_download() as file:click('导出原图')
 assert Path(file.value.path()).read_bytes().startswith(b'\x89PNG')
 click('撤销复核')
 page.keyboard.press('Escape')
 click('导出记录')
 snap('05-导出记录')
 b.close()
 print('PASS')
