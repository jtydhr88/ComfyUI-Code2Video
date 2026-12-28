import sys


class model_management:
    @staticmethod
    def throw_exception_if_processing_interrupted() -> None:
        mm = sys.modules.get("comfy.model_management")
        if mm is not None:
            mm.throw_exception_if_processing_interrupted()
