from pathlib import Path
import requests
from lupa.lua51 import LuaRuntime

lua = LuaRuntime(unpack_returned_tuples=True)
lua.execute('''
local noop=function() end
package.preload['logger']=function() return setmetatable({}, {__index=function() return noop end}) end
package.preload['modules/data/config']=function() return {} end
package.preload['ui/network/manager']=function() return {} end
package.preload['util']=function() return {} end
''')
base = 'https://raw.githubusercontent.com/qewer33/quickrss.koplugin/v0.2.1/quickrss.koplugin/modules/'
for name, path in [('modules/lib/xml', 'lib/xml.lua'), ('modules/lib/handler', 'lib/handler.lua')]:
    response = requests.get(base+path, timeout=20)
    response.raise_for_status()
    module = lua.execute(response.text)
    lua.globals().package.loaded[name] = module
response = requests.get(base+'data/parser.lua', timeout=20)
response.raise_for_status()
parser = lua.execute(response.text)
for path in [Path('public/todos.xml'), Path('public/p/principal/f/rt-deutsch.xml')]:
    result, error = parser.parse(path.read_text(encoding='utf-8'))
    assert result, error
    count = len(result['articles'])
    assert count > 0, f'QuickRSS parsed no articles from {path}'
    print({'feed': str(path), 'quickrss_v021_articles': count})
