from mcp.server.fastmcp import FastMCP

server = FastMCP("demo")

@server.tool()
def hello(name:str) -> str:
    return f'hello {name}'

@server.tool()
def squaring(a,b :int) -> int:
    return a**b

server.run()