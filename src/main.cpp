#include <Arduino.h>
#include "app/TinyPhosApp.h"

TinyPhosApp app;
void setup() { app.begin(); }
void loop() { app.update(millis()); }
