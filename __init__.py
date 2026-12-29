WEB_DIRECTORY = "./web/js"


def _add_routes() -> None:
    from server import PromptServer

    from .code2video import example_media, forms, input_files, modelcache
    from .code2video.mcp import register
    from .code2video.media import MediaResolver
    from .code2video.preview.routes import add_routes
    add_routes(PromptServer.instance.routes)
    example_media.add_routes(PromptServer.instance.routes)
    input_files.add_routes(PromptServer.instance.routes)
    forms.add_routes(PromptServer.instance.routes)
    register(PromptServer.instance)
    modelcache.trim(MediaResolver().cache / "blend")


async def comfy_entrypoint():
    from comfy_api.latest import ComfyExtension

    from .code2video.nodes import all_nodes

    class Code2VideoExtension(ComfyExtension):
        async def get_node_list(self):
            return all_nodes()

    _add_routes()
    return Code2VideoExtension()
