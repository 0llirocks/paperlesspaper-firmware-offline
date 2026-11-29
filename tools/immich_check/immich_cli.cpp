// The pure Immich code of the firmware (src/immich.cpp) as a command line tool for the Mac, so that
// immich_check.py can feed it the answers of a real Immich server. Built by immich_check.py.
#include "immich.h"

#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <sstream>
#include <string>
#include <vector>

static std::string readFile(const char *path) {
   std::ifstream in(path, std::ios::binary);
   std::stringstream ss;
   ss << in.rdbuf();
   return ss.str();
}

int main(int argc, char **argv) {
   if (argc < 2)
      return 2;
   const std::string cmd = argv[1];
   std::vector<std::string> rest(argv + 2, argv + argc);

   if (cmd == "albums" && rest.size() == 1) { // album list as the firmware stores it
      std::vector<std::string> ids;
      if (!Immich::parseAlbumList(rest[0], ids))
         return 1;
      printf("%s\n", Immich::joinAlbumList(ids).c_str());
      return 0;
   }
   if (cmd == "base" && rest.size() == 1) {
      printf("%s\n", Immich::baseUrl(rest[0]).c_str());
      return 0;
   }
   if (cmd == "body-random" && rest.size() == 1) {
      std::vector<std::string> ids;
      Immich::parseAlbumList(rest[0], ids);
      printf("%s\n", Immich::randomSearchBody(ids, Immich::RANDOM_COUNT).c_str());
      return 0;
   }
   if (cmd == "body-legacy-random" && rest.size() == 1) {
      printf("%s\n", Immich::legacyRandomSearchBody(rest[0], Immich::RANDOM_COUNT).c_str());
      return 0;
   }
   if (cmd == "body-stats" && rest.size() == 1) {
      printf("%s\n", Immich::legacyStatisticsBody(rest[0]).c_str());
      return 0;
   }
   if (cmd == "path" && rest.size() == 1) {
      printf("%s\n", Immich::previewPath(rest[0]).c_str());
      return 0;
   }
   if (cmd == "stats" && rest.size() == 1) {
      const std::string json = readFile(rest[0].c_str());
      uint32_t total = 0;
      if (!Immich::parseStatisticsTotal(json.data(), json.size(), total))
         return 1;
      printf("%u\n", (unsigned)total);
      return 0;
   }
   if (cmd == "pick" && rest.size() >= 2) { // pick count...
      std::vector<uint32_t> counts;
      for (size_t i = 1; i < rest.size(); i++)
         counts.push_back((uint32_t)strtoul(rest[i].c_str(), nullptr, 10));
      printf("%d\n", Immich::pickWeighted(counts, strtoull(rest[0].c_str(), nullptr, 10) % (Immich::sum(counts) ? Immich::sum(counts) : 1)));
      return 0;
   }
   if (cmd == "choose" && rest.size() == 4) { // file last width height
      const std::string json = readFile(rest[0].c_str());
      std::vector<Immich::Asset> assets;
      if (!Immich::parseAssets(json.data(), json.size(), assets))
         return 1;
      const int w = atoi(rest[2].c_str()), h = atoi(rest[3].c_str());
      const std::string last = rest[1] == "-" ? "" : rest[1];
      printf("chosen %d\n", Immich::chooseAsset(assets, last, w, h));
      for (const Immich::Asset &a : assets)
         printf("asset %s %u %u %d\n", a.id.c_str(), (unsigned)a.width, (unsigned)a.height, Immich::suitsDisplay(a, w, h) ? 1 : 0);
      return 0;
   }
   return 2;
}
