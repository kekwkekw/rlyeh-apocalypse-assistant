"""Small local guide renderer with working relative and web links."""
import html,re

def render_document(source,base=None):
    body=[];in_code=False
    for line in source.splitlines():
        if line.startswith('```'):
            body.append('</pre>' if in_code else '<pre>');in_code=not in_code;continue
        escaped=html.escape(line)
        if in_code:body.append(escaped+'\n');continue
        escaped=re.sub(r'`([^`]+)`',r'<code>\1</code>',escaped)
        def link(match):
            url=html.unescape(match[2])
            if re.match(r'(?i)^(javascript|data):',url):return match[1]
            return '<a href="'+html.escape(url,quote=True)+'">'+match[1]+'</a>'
        escaped=re.sub(r'\[([^\]]+)\]\(([^)]+)\)',link,escaped)
        heading=re.match(r'^(#{1,3}) (.*)',escaped)
        if heading:body.append(f'<h{len(heading[1])}>{heading[2]}</h{len(heading[1])}>')
        elif escaped.strip():body.append('<p>'+escaped+'</p>')
    return '<!doctype html><html lang="ko"><meta charset="utf-8">'+('<base href="'+html.escape(base,quote=True)+'">' if base else '')+'<title>RAA 사용 안내</title><style>body{max-width:900px;margin:30px auto;padding:0 20px;font:16px/1.7 "Malgun Gothic",sans-serif}p{white-space:pre-wrap}code,pre{background:#eee}a{color:#1254a0}</style>'+''.join(body)+'</html>'
