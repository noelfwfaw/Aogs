from alasio.config.entry.mod_entry import ModEntry
from alasio.config_dev.gen_index import IndexGenerator
from alasio.ext import env
from alasio.logger import logger


class Generator(IndexGenerator):
    def generate_gui_file(self, gitadd=None):
        """Keep Aogs's customized gui.py (with process-wide log redaction) instead of Alasio defaults."""
        return

    def _generate_deploy_template(self, gitadd=None):
        """Keep Aogs's customized deploy.template.yaml instead of Alasio defaults."""
        return


if __name__ == '__main__':
    env.set_project_root(__file__, up=3)
    logger.mute(fd=True)
    entry = ModEntry.create(__file__, uppath=3)
    logger.info(f'ModEntry: {entry.data}')
    self = Generator(entry)
    self.generate()
