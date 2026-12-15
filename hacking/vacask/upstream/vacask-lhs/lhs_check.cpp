// Latin hypercube check of VACASK's MCData (lib/rpnevalctx.cpp), driven the
// way the mc command (simulator/cmd.cpp) drives it: the first sample creates
// the generators (retrieveOrAdd), every later sample calls advance() first.
// With N samples every generator must use each of its N bins exactly once.
//
//   g++ -std=c++20 -I$VACASK/include lhs_check.cpp $VACASK/lib/rpnevalctx.cpp \
//       $VACASK/lib/identifier.cpp $VACASK/lib/pool.cpp -o lhs_check
//   ./lhs_check [samples [generators]]      (default 10 1, as lhs.sim)
//
// With seed 1 and one generator the values are those of lhs.sim (aunif(0.5,
// 0.5) is the raw uniform number). Exit status 1 if a bin is used twice.
#include "rpnevalctx.h"
#include <cstdio>
#include <cstdlib>
#include <string>
#include <vector>
using namespace sim;

int main(int argc, char** argv) {
    size_t n = argc > 1 ? std::strtoul(argv[1], nullptr, 10) : 10;
    size_t ngen = argc > 2 ? std::strtoul(argv[2], nullptr, 10) : 1;
    MCData mc;
    mc.setSeed(1);
    mc.setLHSamples(n);
    std::vector<MCData::MCGeneratorId> ids;
    std::vector<std::string> names;
    for (size_t k = 0; k < ngen; k++) {
        names.push_back("x" + std::to_string(k));
        ids.emplace_back(MCData::CtxType::Parameters, Id::createStatic("p"),
                         Id::createStatic(names.back().c_str()), 0);
    }
    std::vector<std::vector<double>> val(ngen);
    for (size_t s = 0; s < n; s++) {
        if (s > 0)
            mc.advance();
        for (size_t k = 0; k < ngen; k++)
            val[k].push_back(mc.retrieveOrAdd(ids[k]));
    }
    int bad = 0;
    for (size_t k = 0; k < ngen; k++) {
        std::vector<int> count(n, 0);
        std::printf("%s values:", names[k].c_str());
        for (auto v : val[k])
            std::printf(" %.6f", v);
        std::printf("\n%s bins  :", names[k].c_str());
        for (auto v : val[k]) {
            size_t b = size_t(v * n);
            std::printf(" %zu", b);
            count[b]++;
        }
        std::printf("  ->");
        bool ok = true;
        for (size_t b = 0; b < n; b++) {
            if (count[b] != 1) {
                std::printf(" bin %zu used %d times;", b, count[b]);
                ok = false;
            }
        }
        std::printf("%s\n", ok ? " each bin once" : "");
        bad |= !ok;
    }
    return bad;
}
