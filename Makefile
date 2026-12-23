VERSION := 3.0.0

.PHONY: deb test clean deb-monitor test-monitor

deb:
	./wallpaper-slideshow/packaging/build-deb.sh $(VERSION)

test:
	cd wallpaper-slideshow && python3 -m unittest discover -s tests -v
	bash -n wallpaper-slideshow/packaging/build-deb.sh
	@echo "sintaxe ok"

# ---- system-monitor ----

deb-monitor:
	./system-monitor/packaging/build-deb.sh 1.0.0

test-monitor:
	cd system-monitor && /usr/bin/python3 -m unittest discover -s tests -v
	bash -n system-monitor/packaging/build-deb.sh
	@echo "sintaxe ok"

clean:
	rm -rf dist