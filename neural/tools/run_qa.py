"""Run the V9.2 deformation screen (edon_v92_qa.py) with its helper module on the import path."""
import runpy, sys
qa_dir = sys.argv[1]
sys.path.insert(0, qa_dir)
sys.argv = [qa_dir + "/edon_v92_qa.py"] + sys.argv[2:]
runpy.run_path(qa_dir + "/edon_v92_qa.py", run_name="__main__")
